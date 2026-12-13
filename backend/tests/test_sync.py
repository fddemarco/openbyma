import pathlib
import shutil

import fastapi
import pytest
from fastapi.testclient import TestClient

from app import storage, warehouse
from app.admin_api.routers import sync
from app.config import Settings


class FolderHub:
    """A ``DatasetHub`` backed by a local folder."""

    def __init__(self, root: pathlib.Path) -> None:
        self.root = root
        self.messages: list[str] = []

    def pull(self, directory: pathlib.Path) -> None:
        if self.root.exists():
            shutil.copytree(self.root, directory, dirs_exist_ok=True)

    def push(self, directory: pathlib.Path, message: str) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.copytree(directory, self.root)
        self.messages.append(message)


class RecordingDispatcher:
    def __init__(self) -> None:
        self.inputs: list[storage.WorkflowInputs] = []

    def dispatch(self, inputs: storage.WorkflowInputs) -> None:
        self.inputs.append(inputs)


def app_of(client: TestClient) -> fastapi.FastAPI:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    return app


def seed() -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute("CREATE TABLE byma.candles AS SELECT 'GGAL' AS symbol, 1.5 AS close")
        duck_cursor.execute("CREATE TABLE byma._dlt_pipeline_state AS SELECT 7 AS version")
        duck_cursor.execute("CREATE VIEW byma.recent AS SELECT * FROM byma.candles")


def count(sql: str) -> int:
    with warehouse.cursor() as duck_cursor:
        row = duck_cursor.execute(sql).fetchone()
    assert row is not None
    return int(row[0])


def test_publish_then_restore_round_trips_tables_and_dlt_state(
    client: TestClient, tmp_path: pathlib.Path
) -> None:
    seed()
    hub = FolderHub(tmp_path / "hub")
    dlt_dir = tmp_path / "dlt"
    (dlt_dir / "pipeline_1").mkdir(parents=True)
    snapshot = storage.Snapshot(hub, tmp_path / "snapshot", dlt_dir)
    app_of(client).dependency_overrides[sync.get_snapshot] = lambda: snapshot

    published = client.post("/api/sync/push").json()
    assert published["tables"] == ["byma._dlt_pipeline_state", "byma.candles"]
    assert hub.messages == ["Published from the app"]

    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("DROP VIEW byma.recent")
        duck_cursor.execute("DROP TABLE byma.candles")
        duck_cursor.execute("DELETE FROM byma._dlt_pipeline_state")
    restored = client.post("/api/sync/pull").json()
    assert sorted(restored["tables"]) == ["byma._dlt_pipeline_state", "byma.candles"]
    assert count("SELECT count(*) FROM byma.candles") == 1
    assert count("SELECT version FROM byma._dlt_pipeline_state") == 7
    assert not dlt_dir.exists()  # dlt restores its cursors from the imported tables


def test_restore_before_the_first_publish_keeps_an_empty_warehouse(
    client: TestClient, tmp_path: pathlib.Path
) -> None:
    snapshot = storage.Snapshot(FolderHub(tmp_path / "missing"), tmp_path / "s", tmp_path / "d")
    app_of(client).dependency_overrides[sync.get_snapshot] = lambda: snapshot
    assert client.post("/api/sync/pull").json() == {"tables": []}


def test_unconfigured_sync_answers_409(client: TestClient) -> None:
    status = client.get("/api/sync").json()
    assert status == {"dataset": None, "database": "sqlite", "workflow_dispatch": False}
    response = client.post("/api/sync/pull")
    assert response.status_code == 409
    assert "GCS_BUCKET" in response.json()["detail"]
    assert client.post("/api/sync/workflow", json={}).status_code == 409


def test_workflow_dispatch_passes_the_recovery_range(client: TestClient) -> None:
    dispatcher = RecordingDispatcher()
    app_of(client).dependency_overrides[sync.get_dispatcher] = lambda: dispatcher
    body = {"sources": "yahoo", "recover": {"start": "2026-11-02", "end": "2026-11-06"}}
    assert client.post("/api/sync/workflow", json=body).status_code == 202
    assert client.post("/api/sync/workflow", json={"sources": "nyse"}).status_code == 422
    assert [i.model_dump() for i in dispatcher.inputs] == [
        {"sources": "yahoo", "recover_from": "2026-11-02", "recover_to": "2026-11-06"}
    ]


@pytest.mark.parametrize(
    ("database_url", "expected"),
    [
        (None, "sqlite:///"),
        ("postgresql://user:secret@host/db?sslmode=require", "postgresql+psycopg://user"),
        ("postgres://user@host/db", "postgresql+psycopg://user@host/db"),
    ],
)
def test_app_database_url(database_url: str | None, expected: str, tmp_path: pathlib.Path) -> None:
    settings = Settings(data_dir=tmp_path, database_url=database_url)
    assert settings.app_database_url().startswith(expected)


def test_a_folder_stands_in_for_the_bucket(tmp_path: pathlib.Path) -> None:
    folder = tmp_path / "published"
    hub = storage.FolderHub(folder)
    empty = tmp_path / "empty"
    empty.mkdir()
    hub.pull(empty)
    assert list(empty.iterdir()) == []

    exported = tmp_path / "export" / "byma"
    exported.mkdir(parents=True)
    (exported / "candles.parquet").write_bytes(b"one")
    hub.push(tmp_path / "export", "first")
    (exported / "candles.parquet").write_bytes(b"two")
    hub.push(tmp_path / "export", "second")
    restored = tmp_path / "restored"
    restored.mkdir()
    hub.pull(restored)
    assert (restored / "byma" / "candles.parquet").read_bytes() == b"two"
