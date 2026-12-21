"""The daily chain: when it runs next, how the last one went, and a button to run it now."""

import functools

import fastapi
import pydantic
import sqlmodel
from pydantic_extra_types import pendulum_dt

from app import config, db, market, models, schedule, storage
from app.admin_api import launch

router = fastapi.APIRouter(prefix="/schedule", tags=["schedule"])


class ScheduleRead(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    enabled: bool = pydantic.Field(description="DAILY_RUN_AT is set")
    run_at: str | None = pydantic.Field(None, description="HH:MM, Buenos Aires")
    timezone: str
    next_run: pendulum_dt.DateTime | None = None
    running: bool
    last: schedule.ChainResult | None = pydantic.Field(
        None, description="The last chain since the API started"
    )


def new_session() -> sqlmodel.Session:
    return sqlmodel.Session(db.get_engine())


def busy(job: storage.RunJob | None) -> str | None:
    with new_session() as session:
        return launch.busy_reason(session, job)


def daily_chain(job: storage.RunJob | None) -> schedule.Chain:
    """The chain in this process, or as an execution of the run job when RUN_JOB is set."""
    if job is None:
        return schedule.DailyChain(new_session)
    return schedule.RemoteChain(job.start_chain, lambda: busy(job))


@functools.cache
def get_scheduler() -> schedule.DailyScheduler:
    """One scheduler per process, started by the app's lifespan. Tests override it."""
    return schedule.DailyScheduler(
        daily_chain(storage.get_run_job()),
        schedule.parse_time(config.get_settings().daily_run_at),
        schedule.ran_on(new_session, market.BYMA),
    )


def read(scheduler: schedule.DailyScheduler) -> ScheduleRead:
    run_at = scheduler.run_at
    return ScheduleRead(
        enabled=run_at is not None,
        run_at=f"{run_at.hour:02d}:{run_at.minute:02d}" if run_at is not None else None,
        timezone=market.BUENOS_AIRES,
        next_run=scheduler.next_run(),
        running=scheduler.running(),
        last=scheduler.last,
    )


@router.get("")
def status(
    scheduler: schedule.DailyScheduler = fastapi.Depends(get_scheduler),
) -> ScheduleRead:
    return read(scheduler)


@router.post("/run", status_code=202)
def run_now(
    background: fastapi.BackgroundTasks,
    scheduler: schedule.DailyScheduler = fastapi.Depends(get_scheduler),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    job: storage.RunJob | None = fastapi.Depends(launch.get_run_job),
) -> ScheduleRead:
    """Run the chain now (any day), in the background; the Runs page shows each load. 409
    while the chain, another run or a job execution hasn't finished."""
    if scheduler.running():
        raise fastapi.HTTPException(409, "The daily chain is already running")
    launch.ensure_idle(session, job)
    background.add_task(scheduler.run_now)
    return read(scheduler)
