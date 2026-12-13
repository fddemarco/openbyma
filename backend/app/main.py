import contextlib
import logging
import pathlib
from collections.abc import AsyncGenerator

import fastapi
import sqlmodel
from fastapi import responses, staticfiles
from fastapi.middleware import cors

from app import config, db, etl, logs, storage, warehouse
from app.routers import (
    alerts,
    calendar,
    cedears,
    compare,
    data,
    health,
    holdings,
    indicators,
    instruments,
    pipelines,
    portfolio,
    runs,
    schedule,
    search,
    signals,
    strategies,
    summary,
    sync,
    transform,
)

log = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(_: fastapi.FastAPI) -> AsyncGenerator[None]:
    logs.configure_logging()
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        etl.expire_stale_runs(session)
    if config.get_settings().restore_on_startup:
        storage.get_snapshot().restore()
    log.info("API started (data dir %s)", config.get_settings().data_dir)
    scheduler = schedule.get_scheduler()
    scheduler.start()
    yield
    scheduler.stop()
    warehouse.close()


def create_app() -> fastapi.FastAPI:
    app = fastapi.FastAPI(title="OpenBYMA", lifespan=lifespan)
    app.add_middleware(
        cors.CORSMiddleware,
        allow_origins=config.get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api = fastapi.APIRouter(prefix="/api")
    for module in (
        health,
        pipelines,
        runs,
        data,
        calendar,
        transform,
        indicators,
        signals,
        portfolio,
        search,
        cedears,
        compare,
        summary,
        holdings,
        strategies,
        sync,
        instruments,
        alerts,
        schedule,
    ):
        api.include_router(module.router)
    app.include_router(api)
    static_dir = config.get_settings().static_dir
    if static_dir is not None:
        mount_frontend(app, static_dir)
    return app


def mount_frontend(app: fastapi.FastAPI, static_dir: pathlib.Path) -> None:
    """Serve the built UI; other paths get index.html so the Vue router handles them."""
    index = static_dir / "index.html"
    app.mount("/assets", staticfiles.StaticFiles(directory=static_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> responses.FileResponse:
        if path.startswith("api/"):
            raise fastapi.HTTPException(404, "Not Found")
        candidate = (static_dir / path).resolve()
        inside = candidate.is_relative_to(static_dir.resolve())
        return responses.FileResponse(
            candidate if path and inside and candidate.is_file() else index
        )


app = create_app()
