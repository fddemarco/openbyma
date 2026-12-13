"""The admin app: loads, dbt, the warehouse snapshot, the daily chain and the CEDEAR
mapping. It never reads or changes anyone's holdings, alerts or strategies; that is the
user app (``app.user_api``)."""

import contextlib
import logging
from collections.abc import AsyncGenerator

import fastapi
import sqlmodel

from app import config, db, etl, identity, logs, storage, warehouse, web
from app.admin_api import access
from app.admin_api.routers import (
    calendar,
    cedears,
    data,
    pipelines,
    runs,
    schedule,
    sync,
    transform,
)

log = logging.getLogger(__name__)

ROUTERS = (pipelines, runs, data, calendar, transform, sync, schedule, cedears)


def api_router() -> fastapi.APIRouter:
    """Every admin route, under /api, each one for admins only."""
    api = fastapi.APIRouter(prefix="/api", dependencies=[fastapi.Depends(access.require_admin)])
    for module in ROUTERS:
        api.include_router(module.router)
    return api


def start() -> None:
    logs.configure_logging()
    identity.get_authenticator()
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        etl.expire_stale_runs(session)
    if config.get_settings().restore_on_startup:
        storage.get_snapshot().restore()
    schedule.get_scheduler().start()
    log.info("Admin API started (data dir %s)", config.get_settings().data_dir)


def stop() -> None:
    schedule.get_scheduler().stop()
    warehouse.close()


@contextlib.asynccontextmanager
async def lifespan(_: fastapi.FastAPI) -> AsyncGenerator[None]:
    start()
    yield
    stop()


def create_app() -> fastapi.FastAPI:
    return web.finish(web.new_app("OpenBYMA admin", lifespan), api_router())


__all__ = ["ROUTERS", "api_router", "create_app", "start", "stop"]
