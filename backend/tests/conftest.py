import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import testclient

from app import etl
from tests import app_runner, sample_source

# Keep test runs off the network: dlt and dbt send anonymous usage events by default.
os.environ.setdefault("RUNTIME__DLTHUB_TELEMETRY", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
# The Makefile exports SNAPSHOT_FOLDER for the dev servers, and a shell may carry the deployed
# apps' settings; tests choose their own storage and identity.
for name in ("SNAPSHOT_FOLDER", "WAREHOUSE_DIR", "AUTH_MODE", "IAP_AUDIENCE", "ADMIN_EMAILS"):
    os.environ.pop(name, None)


@pytest.fixture(scope="session", autouse=True)
def trackio_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """trackio fixes its data directory when first imported, so set it once per session."""
    directory = tmp_path_factory.mktemp("trackio")
    os.environ["TRACKIO_DIR"] = str(directory)
    return directory


@pytest.fixture(scope="session", autouse=True)
def example_source() -> Iterator[None]:
    """A cheap offline source for pipeline and run tests; the app itself has none."""
    etl.SOURCES["example"] = sample_source.example_source
    yield
    del etl.SOURCES["example"]


@pytest.fixture(scope="session")
def snapshots(tmp_path_factory: pytest.TempPathFactory) -> app_runner.Snapshots:
    return app_runner.Snapshots(tmp_path_factory.mktemp("snapshots"))


@pytest.fixture
def client(tmp_path: Path) -> Iterator[testclient.TestClient]:
    with app_runner.running_app(tmp_path) as test_client:
        yield test_client
