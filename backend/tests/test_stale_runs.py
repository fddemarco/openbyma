import pendulum
import sqlmodel
from fastapi.testclient import TestClient

from app import db, etl, models


def add_run(session: sqlmodel.Session, status: models.RunStatus, hours_ago: float) -> int:
    run = models.Run(
        pipeline_id=1,
        status=status,
        started_at=pendulum.now("UTC").subtract(minutes=int(hours_ago * 60)),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return models.require_id(run)


def test_expire_stale_runs_marks_old_unfinished_runs_failed(client: TestClient) -> None:
    with sqlmodel.Session(db.get_engine()) as session:
        stale_running = add_run(session, models.RunStatus.running, 5)
        stale_pending = add_run(session, models.RunStatus.pending, 4)
        recent = add_run(session, models.RunStatus.running, 1)
        finished = add_run(session, models.RunStatus.success, 10)

        expired = etl.expire_stale_runs(session)

        assert sorted(models.require_id(run) for run in expired) == [stale_running, stale_pending]
        statuses = {
            run_id: client.get(f"/api/runs/{run_id}").json()
            for run_id in (stale_running, stale_pending, recent, finished)
        }
    assert statuses[stale_running]["status"] == "failed"
    assert statuses[stale_running]["error"] == etl.runner.STALE_ERROR
    assert statuses[stale_running]["finished_at"] is not None
    assert statuses[stale_pending]["status"] == "failed"
    assert statuses[recent]["status"] == "running"
    assert statuses[finished]["status"] == "success"


def test_expire_stale_runs_limited_to_one_pipeline(client: TestClient) -> None:
    other = client.post("/api/pipelines", json={"name": "demo", "source": "example"}).json()["id"]
    with sqlmodel.Session(db.get_engine()) as session:
        run = models.Run(
            pipeline_id=other,
            status=models.RunStatus.running,
            started_at=pendulum.now("UTC").subtract(hours=5),
        )
        session.add(run)
        session.commit()
        assert etl.expire_stale_runs(session, pipeline_id=other + 1) == []
        assert len(etl.expire_stale_runs(session, pipeline_id=other)) == 1


def test_new_run_expires_stale_run_of_same_pipeline(client: TestClient) -> None:
    pipeline_id = client.post(
        "/api/pipelines", json={"name": "demo", "source": "example", "params": {"rows": 3}}
    ).json()["id"]
    with sqlmodel.Session(db.get_engine()) as session:
        run = models.Run(
            pipeline_id=pipeline_id,
            status=models.RunStatus.running,
            started_at=pendulum.now("UTC").subtract(hours=6),
        )
        session.add(run)
        session.commit()
        session.refresh(run)
        stale_id = models.require_id(run)

    client.post(f"/api/pipelines/{pipeline_id}/run")

    stale = client.get(f"/api/runs/{stale_id}").json()
    assert stale["status"] == "failed"
    assert "killed" in stale["error"]
