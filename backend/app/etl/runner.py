"""Executes a configured pipeline with dlt and records the outcome as a Run."""

import contextlib
import logging
import threading
import time
import traceback
from collections.abc import Callable, Generator

import dlt
import pendulum
import sqlmodel
from dlt.common import pipeline as dlt_pipeline

from app import config, db, logs, models, warehouse
from app.etl import cloud_logs, registry

log = logging.getLogger(__name__)

# DuckDB has one writer; also makes per-run warning capture unambiguous.
_run_lock = threading.Lock()

# On top of RUN_TIMEOUT_MINUTES: a run job restores the snapshot before the run starts and
# publishes it after, all within the job's timeout, so a run row can't outlive this.
STALE_GRACE = pendulum.duration(minutes=10)


def run_timeout() -> pendulum.Duration:
    return pendulum.duration(minutes=config.get_settings().run_timeout_minutes)


def stale_error(timeout: pendulum.Duration) -> str:
    return (
        f"Stopped before finishing: it hit the {int(timeout.total_minutes())} min limit, "
        "or the process running it was killed"
    )


# Called with the pipeline after a run that loaded data (success or partial).
AfterRun = Callable[[models.Pipeline], None]


@contextlib.contextmanager
def exclusive() -> Generator[None]:
    """Hold the run lock: no pipeline runs while the block replaces warehouse tables."""
    with _run_lock:
        yield


def expire_stale_runs(
    session: sqlmodel.Session, pipeline_id: int | None = None, now: pendulum.DateTime | None = None
) -> list[models.Run]:
    """Mark runs left ``pending`` or ``running`` by a killed process as failed.

    Runs share the app database with other processes (the CLI, the jobs), so a run is only
    taken as abandoned once it is older than the run timeout plus ``STALE_GRACE``. Its finish
    is set to its start plus the timeout, the latest it could have ended, so its duration
    isn't the time until someone noticed. ``pipeline_id`` limits the check to one pipeline.
    Returns the runs marked failed.
    """
    timeout = run_timeout()
    now = now or pendulum.now("UTC")
    cutoff = now - timeout - STALE_GRACE
    query = sqlmodel.select(models.Run).where(
        sqlmodel.col(models.Run.status).in_([models.RunStatus.pending, models.RunStatus.running])
    )
    if pipeline_id is not None:
        query = query.where(models.Run.pipeline_id == pipeline_id)
    stale = [
        run
        for run in session.exec(query).all()
        if pendulum.instance(run.started_at, tz="UTC") < cutoff
    ]
    for run in stale:
        log.warning("Run %s: %s since %s, marked failed", run.id, run.status, run.started_at)
        run.status = models.RunStatus.failed
        run.error = stale_error(timeout)
        run.finished_at = pendulum.instance(run.started_at, tz="UTC") + timeout
    if stale:
        session.commit()
    return stale


def active_runs(session: sqlmodel.Session) -> list[models.Run]:
    """Runs of any pipeline still pending or running, in any process, after expiring the
    abandoned ones: the app starts a new run only when this is empty."""
    expire_stale_runs(session)
    query = (
        sqlmodel.select(models.Run)
        .where(
            sqlmodel.col(models.Run.status).in_(
                [models.RunStatus.pending, models.RunStatus.running]
            )
        )
        .order_by(sqlmodel.col(models.Run.id))
    )
    return list(session.exec(query).all())


def create_run(
    session: sqlmodel.Session,
    pipeline: models.Pipeline,
    trigger: models.RunTrigger = models.RunTrigger.app,
    recover: models.DateRange | None = None,
) -> models.Run:
    """Queue a run. ``recover`` makes it a recovery run: that range is loaded again,
    without moving the incremental cursors (only sources in ``RECOVERABLE``)."""
    if recover is not None and pipeline.source not in registry.RECOVERABLE:
        raise ValueError(f"Source {pipeline.source!r} has no recovery runs")
    expire_stale_runs(session, models.require_id(pipeline))
    run = models.Run(
        pipeline_id=models.require_id(pipeline),
        trigger=trigger,
        recover_from=recover.start if recover else None,
        recover_to=recover.end if recover else None,
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def new_session() -> sqlmodel.Session:
    # Rows stay readable after commit, so nothing reopens a transaction on its own.
    return sqlmodel.Session(db.get_engine(), expire_on_commit=False)


def execute_run(
    run_id: int, refresh: dlt_pipeline.TRefreshMode | None = None, after: AfterRun | None = None
) -> None:
    """Run in a background thread: load data into DuckDB and update the Run row.

    ``refresh`` is passed to dlt (e.g. ``"drop_sources"`` for a full reload).
    Runs are serialized (DuckDB has a single writer); a queued run stays
    ``pending`` until the previous one finishes. WARNING logs emitted under
    ``app`` during the run are stored on ``Run.warnings``. ``after`` runs once the run
    has loaded data (the alert check), still holding the run lock.

    No database session stays open during the load: Postgres (Neon) ends connections left
    idle in a transaction, and the run could then never record how it ended.
    """
    with _run_lock:
        with new_session() as session:
            run = session.get(models.Run, run_id)
            if run is None:
                log.warning("Run %s not found", run_id)
                return
            pipeline = session.get(models.Pipeline, run.pipeline_id)
            if pipeline is None:  # deleted between queueing and running
                log.warning("Run %s: pipeline %s no longer exists", run.id, run.pipeline_id)
                run.status = models.RunStatus.failed
                run.error = f"Pipeline {run.pipeline_id} no longer exists"
                run.finished_at = models.utcnow()
                session.commit()
                return
            run.status = models.RunStatus.running
            started_at = pendulum.now("UTC")
            run.logs_url = cloud_logs.logs_url(started_at, started_at + run_timeout())
            session.commit()
        log.info(
            "Run %s: pipeline %r (source %s, dataset %s) started, params=%s, refresh=%s",
            run.id,
            pipeline.name,
            pipeline.source,
            pipeline.dataset,
            pipeline.params,
            refresh,
        )
        started = time.monotonic()
        status = models.RunStatus.success
        rows_loaded: int | None = None
        error: str | None = None

        with logs.capture_warnings() as run_log:
            try:
                params = dict(pipeline.params)
                if run.recover_from is not None:
                    params["recover_from"] = run.recover_from.isoformat()
                    if run.recover_to is not None:
                        params["recover_to"] = run.recover_to.isoformat()
                source = registry.get_source(pipeline.source, params)
                dlt_pipeline = dlt.pipeline(
                    pipeline_name=f"pipeline_{pipeline.id}",
                    destination=dlt.destinations.duckdb(warehouse.get_connection()),
                    dataset_name=pipeline.dataset,
                    pipelines_dir=str(config.get_settings().dlt_dir()),
                )
                if refresh is None:
                    dlt_pipeline.run(source)
                else:
                    dlt_pipeline.run(source, refresh=refresh)
                trace = dlt_pipeline.last_trace
                normalize = trace.last_normalize_info if trace is not None else None
                counts = normalize.row_counts if normalize is not None else {}
                tables = {t: n for t, n in counts.items() if not t.startswith("_dlt")}
                rows_loaded = sum(tables.values())
                log.info("Run %s: loaded %s rows %s", run.id, rows_loaded, tables)
            except Exception as exc:
                log.exception("Run %s: pipeline %r failed", run.id, pipeline.name)
                status = models.RunStatus.failed
                error = f"{exc}\n\n{traceback.format_exc()}"

        # The failure itself lives in `error`; keep `warnings` for the other messages.
        warnings = [w for w in run_log.warnings if not w.startswith(f"Run {run.id}: pipeline")]
        if status == models.RunStatus.success and run_log.incomplete:
            status = models.RunStatus.partial
        with new_session() as session:
            finished = session.get(models.Run, run_id)
            if finished is None:
                log.warning("Run %s was deleted while it ran", run_id)
                return
            finished.status = status
            finished.rows_loaded = rows_loaded
            finished.error = error
            finished.warnings = warnings
            finished.finished_at = models.utcnow()
            finished.logs_url = (
                cloud_logs.logs_url(started_at, pendulum.now("UTC")) or finished.logs_url
            )
            session.commit()
        log.info(
            "Run %s: %s in %.1fs with %d warning(s)",
            run_id,
            status,
            time.monotonic() - started,
            len(warnings),
        )
        if after is not None and status in (models.RunStatus.success, models.RunStatus.partial):
            after(pipeline)
