import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import warehouse
from app.config import get_settings
from app.db import init_db
from app.logs import configure_logging
from app.routers import (
    alerts,
    calendar,
    cedears,
    data,
    health,
    holdings,
    indicators,
    instruments,
    pipelines,
    portfolio,
    runs,
    search,
    signals,
    strategies,
    summary,
    sync,
    transform,
)

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    configure_logging()
    init_db()
    log.info("API started (data dir %s)", get_settings().data_dir)
    yield
    warehouse.close()


def create_app() -> FastAPI:
    app = FastAPI(title="OpenBYMA", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api = APIRouter(prefix="/api")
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
        summary,
        holdings,
        strategies,
        sync,
        instruments,
        alerts,
    ):
        api.include_router(module.router)
    app.include_router(api)
    return app


app = create_app()
