"""One run at a time, and runs started as executions of the run job (RUN_JOB)."""

import json

import fastapi
import httpx
import pendulum
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import config, db, etl, models, schedule, storage
from app.admin_api import launch
from app.admin_api.routers import schedule as schedule_router
from app.admin_api.routers import sync


class FakeJob:
    """A Cloud Run job: records the executions started, reports the ones still running."""

    def __init__(self, active: list[str] | None = None, fail: bool = False) -> None:
        self.active = active or []
        self.fail = fail
        self.started: list[list[str] | None] = []

    def start(self, args: list[str] | None = None, env: dict[str, str] | None = None) -> str:
        if self.fail:
            request = httpx.Request("POST", "https://run.googleapis.com/v2/job:run")
            raise httpx.HTTPStatusError(
                "403", request=request, response=httpx.Response(403, request=request)
            )
        self.started.append(args)
        return "projects/p/locations/r/jobs/openbyma-run/executions/openbyma-run-abc12"

    def active_executions(self) -> list[str]:
        return self.active


def use_job(client: TestClient, job: storage.RunJob | None) -> None:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[launch.get_run_job] = lambda: job


def demo_pipeline(client: TestClient) -> int:
    return client.post(
        "/api/pipelines", json={"name": "demo", "source": "example", "params": {"rows": 3}}
    ).json()["id"]


def add_running(pipeline_id: int, minutes_ago: int = 5) -> int:
    with sqlmodel.Session(db.get_engine()) as session:
        run = models.Run(
            pipeline_id=pipeline_id,
            status=models.RunStatus.running,
            started_at=pendulum.now("UTC").subtract(minutes=minutes_ago),
        )
        session.add(run)
        session.commit()
        session.refresh(run)
        return models.require_id(run)


def test_second_run_is_refused_while_one_runs(client: TestClient) -> None:
    pipeline_id = demo_pipeline(client)
    running = add_running(pipeline_id)

    response = client.post(f"/api/pipelines/{pipeline_id}/run")

    assert response.status_code == 409
    assert response.json()["detail"] == f"Run {running} is still running: one run at a time"
    candles = client.post(
        "/api/pipelines", json={"name": "candles", "source": "byma_candles"}
    ).json()["id"]
    recovery = client.post(f"/api/pipelines/{candles}/recover", json={"start": "2026-12-01"})
    assert recovery.status_code == 409


def test_runs_one_after_another_still_work(client: TestClient) -> None:
    pipeline_id = demo_pipeline(client)
    for _ in range(2):
        response = client.post(f"/api/pipelines/{pipeline_id}/run")
        assert response.status_code == 202
        assert client.get(f"/api/runs/{response.json()['id']}").json()["status"] == "success"


def test_an_abandoned_run_does_not_block(client: TestClient) -> None:
    pipeline_id = demo_pipeline(client)
    add_running(pipeline_id, minutes_ago=300)
    assert client.post(f"/api/pipelines/{pipeline_id}/run").status_code == 202


def test_run_starts_an_execution_of_the_run_job(client: TestClient) -> None:
    job = FakeJob()
    use_job(client, storage.RunJob(job))
    pipeline_id = demo_pipeline(client)

    response = client.post(f"/api/pipelines/{pipeline_id}/run")

    assert response.status_code == 202
    run = response.json()
    assert job.started == [["run", str(run["id"])]]
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "pending"
    again = client.post(f"/api/pipelines/{pipeline_id}/run")
    assert again.status_code == 409


def test_a_running_execution_of_any_job_blocks_a_run(client: TestClient) -> None:
    weekly = FakeJob(active=["projects/p/locations/r/jobs/openbyma-weekly/executions/wk-1"])
    run_job = FakeJob()
    use_job(client, storage.RunJob(run_job, [weekly]))
    pipeline_id = demo_pipeline(client)

    response = client.post(f"/api/pipelines/{pipeline_id}/run")

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Cloud Run execution wk-1 is still running: one run at a time"
    )
    assert run_job.started == []


def test_run_job_that_wont_start_fails_the_run(client: TestClient) -> None:
    use_job(client, storage.RunJob(FakeJob(fail=True)))
    pipeline_id = demo_pipeline(client)

    response = client.post(f"/api/pipelines/{pipeline_id}/run")

    assert response.status_code == 502
    (run,) = client.get("/api/runs").json()
    assert run["status"] == "failed"
    assert run["error"].startswith("Could not start the run job")
    assert client.post(f"/api/pipelines/{pipeline_id}/run").status_code == 502


def test_weekly_job_waits_for_a_running_run(client: TestClient) -> None:
    pipeline_id = demo_pipeline(client)
    add_running(pipeline_id)

    class Dispatcher:
        def dispatch(self, inputs: storage.WorkflowInputs) -> None:
            raise AssertionError("must not start")

    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[sync.get_dispatcher] = Dispatcher
    assert client.post("/api/sync/workflow", json={}).status_code == 409


def test_cloud_run_job_lists_unfinished_executions() -> None:
    pages = [
        {
            "executions": [
                {"name": "jobs/j/executions/a", "completionTime": "2026-12-20T10:00:00Z"},
                {"name": "jobs/j/executions/b"},
            ],
            "nextPageToken": "next",
        },
        {"executions": [{"name": "jobs/j/executions/c"}]},
    ]
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=pages[len(requests) - 1])

    class Tokens:
        def token(self) -> str:
            return "token-1"

    http = httpx.Client(transport=httpx.MockTransport(handle))
    job = storage.CloudRunJob("projects/p/locations/r/jobs/j", Tokens(), http)

    assert job.active_executions() == ["jobs/j/executions/b", "jobs/j/executions/c"]
    assert requests[1].url.params["pageToken"] == "next"


def test_cloud_run_job_starts_with_arguments() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"metadata": {"name": "jobs/j/executions/x"}})

    class Tokens:
        def token(self) -> str:
            return "token-1"

    http = httpx.Client(transport=httpx.MockTransport(handle))
    job = storage.RunJob(storage.CloudRunJob("projects/p/locations/r/jobs/j", Tokens(), http))

    assert job.start_run(7) == "jobs/j/executions/x"
    assert json.loads(requests[0].content) == {
        "overrides": {"containerOverrides": [{"args": ["run", "7"]}]}
    }


def test_run_job_setting(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    assert storage.get_run_job() is None
    monkeypatch.setenv("RUN_JOB", "projects/p/locations/r/jobs/openbyma-run")
    monkeypatch.setenv("WEEKLY_JOB", "projects/p/locations/r/jobs/openbyma-weekly")
    config.get_settings.cache_clear()
    job = storage.get_run_job()
    assert job is not None
    assert len(job.others) == 1


def test_run_on_cloud_run_links_to_its_logs(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    monkeypatch.setenv("CLOUD_RUN_EXECUTION", "openbyma-run-abc12")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "openbyma-test")
    config.get_settings.cache_clear()
    pipeline_id = demo_pipeline(client)
    run_id = add_running(pipeline_id, minutes_ago=0)
    with sqlmodel.Session(db.get_engine()) as session:
        run = session.get(models.Run, run_id)
        assert run is not None
        run.status = models.RunStatus.pending
        session.commit()

    etl.execute_run(run_id)

    url = client.get(f"/api/runs/{run_id}").json()["logs_url"]
    assert url.startswith("https://console.cloud.google.com/logs/query;query=")
    assert "openbyma-run-abc12" in url
    assert url.endswith("?project=openbyma-test")


def test_local_runs_have_no_logs_link(client: TestClient) -> None:
    pipeline_id = demo_pipeline(client)
    run = client.post(f"/api/pipelines/{pipeline_id}/run").json()
    assert client.get(f"/api/runs/{run['id']}").json()["logs_url"] is None


def test_remote_chain_starts_one_execution() -> None:
    job = FakeJob()
    result = schedule.RemoteChain(storage.RunJob(job).start_chain, lambda: None).run()
    assert job.started == [["chain"]]
    assert result.success
    assert [step.detail for step in result.steps] == ["Started openbyma-run-abc12"]


def test_remote_chain_waits_for_a_running_load() -> None:
    job = FakeJob()
    result = schedule.RemoteChain(
        storage.RunJob(job).start_chain, lambda: "Run 4 is still running: one run at a time"
    ).run()
    assert job.started == []
    assert not result.success
    assert result.steps[0].status == "failed"


def test_chain_uses_the_run_job_when_set() -> None:
    assert isinstance(schedule_router.daily_chain(None), schedule.DailyChain)
    remote = schedule_router.daily_chain(storage.RunJob(FakeJob()))
    assert isinstance(remote, schedule.RemoteChain)


def test_run_now_waits_for_a_running_load(client: TestClient) -> None:
    add_running(demo_pipeline(client))
    response = client.post("/api/schedule/run")
    assert response.status_code == 409
    assert "one run at a time" in response.json()["detail"]
