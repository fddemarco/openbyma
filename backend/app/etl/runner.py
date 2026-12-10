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
from dlt.common.pipeline import TRefreshMode
from sqlmodel import Session

from app.config import get_settings
from app.db import get_engine
from app.etl.registry import RECOVERABLE, get_source
from app.logs import capture_warnings
from app.models import DateRange, Pipeline, Run, RunStatus, RunTrigger, require_id, utcnow
from app.warehouse import get_connection

log = logging.getLogger(__name__)

# DuckDB has one writer; also makes per-run warning capture unambiguous.
_run_lock = threading.Lock()

# Longer than any real run (the weekly GitHub job and the Cloud Run job stop at 90 minutes),
# so a run still pending or running after this was left behind by a killed process.
STALE_AFTER = pendulum.duration(hours=3)
STALE_ERROR = "Stopped before finishing: the process running it was killed or timed out"

# Called with the pipeline after a run that loaded data (success or partial).
AfterRun = Callable[[Pipeline], None]


@contextlib.contextmanager
def exclusive() -> Generator[None]:
    """Hold the run lock: no pipeline runs while the block replaces warehouse tables."""
    with _run_lock:
        yield


def expire_stale_runs(
    session: Session, pipeline_id: int | None = None, now: pendulum.DateTime | None = None
) -> list[Run]:
    """Mark runs left ``pending`` or ``running`` by a killed process as failed.

    Runs share the app database with other processes (the CLI, the weekly job), so a run is
    only taken as abandoned once it is older than ``STALE_AFTER``. ``pipeline_id`` limits
    the check to one pipeline. Returns the runs marked failed.
    """
    cutoff = (now or pendulum.now("UTC")).subtract(seconds=int(STALE_AFTER.total_seconds()))
    query = sqlmodel.select(Run).where(
        sqlmodel.col(Run.status).in_([RunStatus.pending, RunStatus.running])
    )
    if pipeline_id is not None:
        query = query.where(Run.pipeline_id == pipeline_id)
    stale = [
        run
        for run in session.exec(query).all()
        if pendulum.instance(run.started_at, tz="UTC") < cutoff
    ]
    for run in stale:
        log.warning("Run %s: %s since %s, marked failed", run.id, run.status, run.started_at)
        run.status = RunStatus.failed
        run.error = STALE_ERROR
        run.finished_at = utcnow()
    if stale:
        session.commit()
    return stale


def create_run(
    session: Session,
    pipeline: Pipeline,
    trigger: RunTrigger = RunTrigger.app,
    recover: DateRange | None = None,
) -> Run:
    """Queue a run. ``recover`` makes it a recovery run: that range is loaded again,
    without moving the incremental cursors (only sources in ``RECOVERABLE``)."""
    if recover is not None and pipeline.source not in RECOVERABLE:
        raise ValueError(f"Source {pipeline.source!r} has no recovery runs")
    expire_stale_runs(session, require_id(pipeline))
    run = Run(
        pipeline_id=require_id(pipeline),
        trigger=trigger,
        recover_from=recover.start if recover else None,
        recover_to=recover.end if recover else None,
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def execute_run(
    run_id: int, refresh: TRefreshMode | None = None, after: AfterRun | None = None
) -> None:
    """Run in a background thread: load data into DuckDB and update the Run row.

    ``refresh`` is passed to dlt (e.g. ``"drop_sources"`` for a full reload).
    Runs are serialized (DuckDB has a single writer); a queued run stays
    ``pending`` until the previous one finishes. WARNING logs emitted under
    ``app`` during the run are stored on ``Run.warnings``. ``after`` runs once the run
    has loaded data (the alert check), still holding the run lock.
    """
    with _run_lock, Session(get_engine()) as session:
        run = session.get(Run, run_id)
        if run is None:
            log.warning("Run %s not found", run_id)
            return
        pipeline = session.get(Pipeline, run.pipeline_id)
        if pipeline is None:  # deleted between queueing and running
            log.warning("Run %s: pipeline %s no longer exists", run.id, run.pipeline_id)
            run.status = RunStatus.failed
            run.error = f"Pipeline {run.pipeline_id} no longer exists"
            run.finished_at = utcnow()
            session.commit()
            return
        run.status = RunStatus.running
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

        with capture_warnings() as run_log:
            try:
                params = dict(pipeline.params)
                if run.recover_from is not None:
                    params["recover_from"] = run.recover_from.isoformat()
                    if run.recover_to is not None:
                        params["recover_to"] = run.recover_to.isoformat()
                source = get_source(pipeline.source, params)
                dlt_pipeline = dlt.pipeline(
                    pipeline_name=f"pipeline_{pipeline.id}",
                    destination=dlt.destinations.duckdb(get_connection()),
                    dataset_name=pipeline.dataset,
                    pipelines_dir=str(get_settings().data_dir / "dlt"),
                )
                if refresh is None:
                    dlt_pipeline.run(source)
                else:
                    dlt_pipeline.run(source, refresh=refresh)
                trace = dlt_pipeline.last_trace
                normalize = trace.last_normalize_info if trace is not None else None
                counts = normalize.row_counts if normalize is not None else {}
                tables = {t: n for t, n in counts.items() if not t.startswith("_dlt")}
                run.rows_loaded = sum(tables.values())
                run.status = RunStatus.success
                log.info("Run %s: loaded %s rows %s", run.id, run.rows_loaded, tables)
            except Exception as exc:
                log.exception("Run %s: pipeline %r failed", run.id, pipeline.name)
                run.status = RunStatus.failed
                run.error = f"{exc}\n\n{traceback.format_exc()}"

        # The failure itself lives in `error`; keep `warnings` for the other messages.
        run.warnings = [w for w in run_log.warnings if not w.startswith(f"Run {run.id}: pipeline")]
        if run.status == RunStatus.success and run_log.incomplete:
            run.status = RunStatus.partial
        run.finished_at = utcnow()
        session.commit()
        log.info(
            "Run %s: %s in %.1fs with %d warning(s)",
            run.id,
            run.status,
            time.monotonic() - started,
            len(run.warnings),
        )
        if after is not None and run.status in (RunStatus.success, RunStatus.partial):
            after(pipeline)
