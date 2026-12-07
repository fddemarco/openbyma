"""Executes a configured pipeline with dlt and records the outcome as a Run."""

import logging
import threading
import time
import traceback

import dlt
from dlt.common.pipeline import TRefreshMode
from sqlmodel import Session

from app.config import get_settings
from app.db import get_engine
from app.etl.registry import get_source
from app.logs import capture_warnings
from app.models import Pipeline, Run, RunStatus, require_id, utcnow
from app.warehouse import get_connection

log = logging.getLogger(__name__)

# DuckDB has one writer; also makes per-run warning capture unambiguous.
_run_lock = threading.Lock()


def create_run(session: Session, pipeline: Pipeline) -> Run:
    run = Run(pipeline_id=require_id(pipeline))
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def execute_run(run_id: int, refresh: TRefreshMode | None = None) -> None:
    """Run in a background thread: load data into DuckDB and update the Run row.

    ``refresh`` is passed to dlt (e.g. ``"drop_sources"`` for a full reload).
    Runs are serialized (DuckDB has a single writer); a queued run stays
    ``pending`` until the previous one finishes. WARNING logs emitted under
    ``app`` during the run are stored on ``Run.warnings``.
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
                source = get_source(pipeline.source, pipeline.params)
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
