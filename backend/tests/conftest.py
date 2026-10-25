import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, warehouse
from app.config import get_settings


@pytest.fixture(scope="session", autouse=True)
def trackio_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """trackio fixes its data directory when first imported, so set it once per session."""
    directory = tmp_path_factory.mktemp("trackio")
    os.environ["TRACKIO_DIR"] = str(directory)
    return directory


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    warehouse.close()

    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client

    warehouse.close()
    get_settings.cache_clear()
    db.get_engine.cache_clear()
