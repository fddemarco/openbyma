"""The daily chain: when it runs next, how the last one went, and a button to run it now."""

import functools

import fastapi
import pydantic
import sqlmodel
from pydantic_extra_types import pendulum_dt

from app import alerts, config, db, market, models, schedule, warehouse
from app.routers import alerts as alerts_router
from app.routers import summary as summary_router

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


@functools.cache
def get_scheduler() -> schedule.DailyScheduler:
    """One scheduler per process, started by the app's lifespan. Tests override it."""
    notifiers = alerts_router.get_notifiers(summary_router.get_mailer())
    after = alerts.AfterLoadCheck(
        new_session, warehouse.get_warehouse, market.NYSE.today, notifiers
    )
    return schedule.DailyScheduler(
        schedule.DailyChain(new_session, after=after),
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
) -> ScheduleRead:
    """Run the chain now (any day), in the background; the Runs page shows each load."""
    if scheduler.running():
        raise fastapi.HTTPException(409, "The daily chain is already running")
    background.add_task(scheduler.run_now)
    return read(scheduler)
