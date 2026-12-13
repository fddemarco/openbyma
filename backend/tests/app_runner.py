"""Start the apps on a data directory, and reuse data directories that are slow to build.

Most tests drive both apps through one client: ``combined_app`` serves the admin routes
and the user routes side by side, each with its own access check, over the same data
directory. ``tests/test_apps.py`` checks that the real apps stay apart."""

import contextlib
import os
import shutil
import tempfile
from collections.abc import AsyncGenerator, Callable, Iterator
from pathlib import Path

import fastapi
import sqlmodel
from fastapi import testclient

from app import admin_api, config, db, identity, models, user_api, users, warehouse, web
from app.admin_api.routers import schedule as schedule_router


def reset_app_state() -> None:
    """Close the warehouse and the app database, and forget the settings read from the env."""
    warehouse.close()
    db.get_engine().dispose()
    db.get_engine.cache_clear()
    config.get_settings.cache_clear()
    schedule_router.get_scheduler.cache_clear()
    identity.reset()


def local_user_id() -> int:
    """The id of the user every request is in local mode (the tests' default)."""
    with sqlmodel.Session(db.get_engine()) as session:
        return models.require_id(
            users.UserStore(session).ensure(config.get_settings().local_user_email)
        )


@contextlib.asynccontextmanager
async def both_lifespans(_: fastapi.FastAPI) -> AsyncGenerator[None]:
    admin_api.start()
    user_api.start()
    yield
    user_api.stop()
    admin_api.stop()


def combined_app() -> fastapi.FastAPI:
    app = web.new_app("OpenBYMA (tests)", both_lifespans)
    app.include_router(admin_api.api_router())
    app.include_router(user_api.api_router())
    return app


@contextlib.contextmanager
def running_app(data_dir: Path) -> Iterator[testclient.TestClient]:
    """Both apps with ``DATA_DIR`` set to ``data_dir``, closed and their files released on
    exit."""
    previous = os.environ.get("DATA_DIR")
    os.environ["DATA_DIR"] = str(data_dir)
    reset_app_state()
    try:
        with testclient.TestClient(combined_app()) as client:
            yield client
    finally:
        reset_app_state()
        if previous is None:
            os.environ.pop("DATA_DIR", None)
        else:
            os.environ["DATA_DIR"] = previous


class Snapshots:
    """Data directories built once per test session and copied into each test that uses them.

    Loading candles, running dbt and building the indicators takes seconds; copying the
    resulting files takes milliseconds, and each test still gets its own files.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def built(self, name: str, build: Callable[[testclient.TestClient], None]) -> Path:
        snapshot = self.root / name
        if not snapshot.exists():
            staging = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=self.root))
            with running_app(staging) as client:
                build(client)
            staging.rename(snapshot)
        return snapshot

    @contextlib.contextmanager
    def client(
        self, name: str, build: Callable[[testclient.TestClient], None], data_dir: Path
    ) -> Iterator[testclient.TestClient]:
        """The app on a copy of snapshot ``name`` in ``data_dir``, built by ``build`` if needed."""
        shutil.copytree(self.built(name, build), data_dir, dirs_exist_ok=True)
        with running_app(data_dir) as client:
            yield client
