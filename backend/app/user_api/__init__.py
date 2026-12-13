"""The user app: each signed-in person's holdings, trades, My instruments, alerts,
strategies and summary, over a read-only copy of the warehouse. It has no routes that load
data, run dbt, push the snapshot or edit the CEDEAR mapping; that is the admin app
(``app.admin_api``)."""

import contextlib
import logging
from collections.abc import AsyncGenerator

import fastapi
import sqlmodel

from app import config, db, identity, logs, storage, users, warehouse, web
from app.user_api import access
from app.user_api.routers import (
    alerts,
    compare,
    holdings,
    indicators,
    instruments,
    me,
    portfolio,
    search,
    signals,
    spreads,
    strategies,
    summary,
)

log = logging.getLogger(__name__)

ROUTERS = (
    me,
    holdings,
    instruments,
    alerts,
    strategies,
    summary,
    signals,
    indicators,
    search,
    spreads,
    compare,
    portfolio,
)


def api_router() -> fastapi.APIRouter:
    """Every user route, under /api, each one for a signed-in user."""
    api = fastapi.APIRouter(prefix="/api", dependencies=[fastapi.Depends(access.current_user)])
    for module in ROUTERS:
        api.include_router(module.router)
    return api


def start() -> None:
    logs.configure_logging()
    identity.get_authenticator()
    settings = config.get_settings()
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        users.claim_legacy_rows(session, settings.legacy_owner())
    if settings.restore_on_startup:
        try:
            storage.get_snapshot().restore()
        except storage.StorageNotConfiguredError as error:
            log.warning("No warehouse snapshot to restore: %s", error)
    log.info("User API started (data dir %s)", settings.data_dir)


def stop() -> None:
    warehouse.close()


@contextlib.asynccontextmanager
async def lifespan(_: fastapi.FastAPI) -> AsyncGenerator[None]:
    start()
    yield
    stop()


def create_app() -> fastapi.FastAPI:
    return web.finish(web.new_app("OpenBYMA", lifespan), api_router())


__all__ = ["ROUTERS", "api_router", "create_app", "start", "stop"]
