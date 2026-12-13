"""What the admin app and the user app share as web apps: the health check, CORS and serving
the built UI. Neither app's routes live here."""

import pathlib

import fastapi
from fastapi import responses, staticfiles
from fastapi.middleware import cors

from app import config
from app.web.health import Health
from app.web.health import router as health_router


def new_app(title: str, lifespan: fastapi.routing.Lifespan[fastapi.FastAPI]) -> fastapi.FastAPI:
    """A FastAPI app with CORS and the unauthenticated health check (Cloud Run's startup
    probe calls it directly, without IAP)."""
    app = fastapi.FastAPI(title=title, lifespan=lifespan)
    app.add_middleware(
        cors.CORSMiddleware,
        allow_origins=config.get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router, prefix="/api")
    return app


def finish(app: fastapi.FastAPI, api: fastapi.APIRouter) -> fastapi.FastAPI:
    """Add the app's API and, when STATIC_DIR is set, its built UI."""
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


__all__ = ["Health", "finish", "health_router", "mount_frontend", "new_app"]
