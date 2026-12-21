import pendulum
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import config, db, etl, models


def add_run(
    session: sqlmodel.Session, status: models.RunStatus, minutes_ago: int, pipeline_id: int = 1
) -> int:
    run = models.Run(
        pipeline_id=pipeline_id,
        status=status,
        started_at=pendulum.now("UTC").subtract(minutes=minutes_ago),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return models.require_id(run)


def test_expire_stale_runs_marks_runs_past_the_timeout_failed(client: TestClient) -> None:
    with sqlmodel.Session(db.get_engine()) as session:
        stale_running = add_run(session, models.RunStatus.running, 50)
        stale_pending = add_run(session, models.RunStatus.pending, 45)
        recent = add_run(session, models.RunStatus.running, 35)
        finished = add_run(session, models.RunStatus.success, 600)

        expired = etl.expire_stale_runs(session)

        assert sorted(models.require_id(run) for run in expired) == [stale_running, stale_pending]
        statuses = {
            run_id: client.get(f"/api/runs/{run_id}").json()
            for run_id in (stale_running, stale_pending, recent, finished)
        }
    assert statuses[stale_running]["status"] == "failed"
    assert "30 min limit" in statuses[stale_running]["error"]
    assert statuses[stale_pending]["status"] == "failed"
    assert statuses[recent]["status"] == "running"
    assert statuses[finished]["status"] == "success"


def test_expired_run_lasts_the_timeout_not_until_noticed(client: TestClient) -> None:
    with sqlmodel.Session(db.get_engine()) as session:
        run_id = add_run(session, models.RunStatus.running, 39 * 60)
        etl.expire_stale_runs(session)
    run = client.get(f"/api/runs/{run_id}").json()
    started = pendulum.parse(run["started_at"])
    finished = pendulum.parse(run["finished_at"])
    assert isinstance(started, pendulum.DateTime)
    assert isinstance(finished, pendulum.DateTime)
    assert (finished - started).in_minutes() == 30


def test_run_timeout_is_a_setting(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUN_TIMEOUT_MINUTES", "120")
    config.get_settings.cache_clear()
    with sqlmodel.Session(db.get_engine()) as session:
        add_run(session, models.RunStatus.running, 50)
        assert etl.expire_stale_runs(session) == []
        stale = add_run(session, models.RunStatus.running, 140)
        assert [run.id for run in etl.expire_stale_runs(session)] == [stale]


def test_expire_stale_runs_limited_to_one_pipeline(client: TestClient) -> None:
    other = client.post("/api/pipelines", json={"name": "demo", "source": "example"}).json()["id"]
    with sqlmodel.Session(db.get_engine()) as session:
        add_run(session, models.RunStatus.running, 300, pipeline_id=other)
        assert etl.expire_stale_runs(session, pipeline_id=other + 1) == []
        assert len(etl.expire_stale_runs(session, pipeline_id=other)) == 1


def test_new_run_expires_stale_run_of_same_pipeline(client: TestClient) -> None:
    pipeline_id = client.post(
        "/api/pipelines", json={"name": "demo", "source": "example", "params": {"rows": 3}}
    ).json()["id"]
    with sqlmodel.Session(db.get_engine()) as session:
        stale_id = add_run(session, models.RunStatus.running, 360, pipeline_id=pipeline_id)

    assert client.post(f"/api/pipelines/{pipeline_id}/run").status_code == 202

    stale = client.get(f"/api/runs/{stale_id}").json()
    assert stale["status"] == "failed"
    assert "killed" in stale["error"]
