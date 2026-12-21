"""Starting loads from the admin app: one at a time, as an execution of the run job when
``RUN_JOB`` is set (Google stops it at the job's timeout), else inside this process."""

import logging

import fastapi
import httpx
import sqlmodel

from app import etl, models, storage

log = logging.getLogger(__name__)


def get_run_job() -> storage.RunJob | None:
    """The run job, or None to run loads in this process (FastAPI dependency; tests override it)."""
    return storage.get_run_job()


def busy_reason(session: sqlmodel.Session, job: storage.RunJob | None) -> str | None:
    """Why a new load can't start now: a run that hasn't finished (in any process, per the app
    database), or a job execution still running (per Cloud Run). None when idle."""
    active = etl.active_runs(session)
    if active:
        run = active[0]
        return f"Run {run.id} is still {run.status.value}: one run at a time"
    if job is not None:
        try:
            executions = job.active_executions()
        except httpx.HTTPError as error:
            raise fastapi.HTTPException(
                502, f"Could not check the Cloud Run jobs: {error}"
            ) from None
        if executions:
            execution = executions[0].rsplit("/", 1)[-1]
            return f"Cloud Run execution {execution} is still running: one run at a time"
    return None


def ensure_idle(session: sqlmodel.Session, job: storage.RunJob | None) -> None:
    reason = busy_reason(session, job)
    if reason is not None:
        raise fastapi.HTTPException(409, reason)


def start(
    session: sqlmodel.Session,
    run: models.Run,
    job: storage.RunJob | None,
    background: fastapi.BackgroundTasks,
) -> None:
    """Run ``run`` in the run job, or in this process after the response."""
    run_id = models.require_id(run)
    if job is None:
        background.add_task(etl.execute_run, run_id)
        return
    try:
        execution = job.start_run(run_id)
    except httpx.HTTPError as error:
        run.status = models.RunStatus.failed
        run.error = f"Could not start the run job: {error}"
        run.finished_at = models.utcnow()
        session.commit()
        session.refresh(run)
        raise fastapi.HTTPException(502, run.error) from None
    log.info("Run %s: started in %s", run_id, execution or "the run job")
