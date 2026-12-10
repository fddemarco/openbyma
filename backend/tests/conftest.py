import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import testclient

from tests import app_runner

# Keep test runs off the network: dlt and dbt send anonymous usage events by default.
os.environ.setdefault("RUNTIME__DLTHUB_TELEMETRY", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")


@pytest.fixture(scope="session", autouse=True)
def trackio_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """trackio fixes its data directory when first imported, so set it once per session."""
    directory = tmp_path_factory.mktemp("trackio")
    os.environ["TRACKIO_DIR"] = str(directory)
    return directory


@pytest.fixture(scope="session")
def snapshots(tmp_path_factory: pytest.TempPathFactory) -> app_runner.Snapshots:
    return app_runner.Snapshots(tmp_path_factory.mktemp("snapshots"))


@pytest.fixture
def client(tmp_path: Path) -> Iterator[testclient.TestClient]:
    with app_runner.running_app(tmp_path) as test_client:
        yield test_client
