import pathlib

import pytest
import sqlmodel
import typer.testing
from fastapi.testclient import TestClient

from app import config, db, etl, models
from scripts import run_job


def pending_run(client: TestClient, source: str = "example") -> int:
    pipeline = client.post(
        "/api/pipelines", json={"name": "demo", "source": source, "params": {"rows": 3}}
    ).json()
    with sqlmodel.Session(db.get_engine()) as session:
        run = etl.create_run(session, session.get_one(models.Pipeline, pipeline["id"]))
        return models.require_id(run)


@pytest.fixture
def folder(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    published = tmp_path / "published"
    published.mkdir()
    monkeypatch.setenv("SNAPSHOT_FOLDER", str(published))
    config.get_settings.cache_clear()
    return published


def test_run_job_runs_and_publishes(client: TestClient, folder: pathlib.Path) -> None:
    run_id = pending_run(client)

    result = typer.testing.CliRunner().invoke(run_job.cli, ["run", str(run_id)])

    assert result.exit_code == 0, result.output
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "success"
    assert list(folder.rglob("*.parquet"))


def test_failed_run_publishes_nothing(client: TestClient, folder: pathlib.Path) -> None:
    run_id = pending_run(client)
    with sqlmodel.Session(db.get_engine()) as session:
        run = session.get_one(models.Run, run_id)
        session.get_one(models.Pipeline, run.pipeline_id).source = "missing"
        session.commit()

    result = typer.testing.CliRunner().invoke(run_job.cli, ["run", str(run_id)])

    assert result.exit_code == 1
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "failed"
    assert not list(folder.rglob("*.parquet"))
