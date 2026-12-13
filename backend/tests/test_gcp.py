import json
import pathlib
import urllib.parse

import fastapi
import httpx
import pytest
from fastapi.testclient import TestClient

from app import storage
from app.admin_api.routers import sync
from app.config import Settings, get_settings


class StaticTokens:
    def token(self) -> str:
        return "token-1"


class FakeBucket:
    """Just enough of the GCS JSON API: list, download, media upload and delete."""

    def __init__(self, objects: dict[str, bytes], page_size: int = 2) -> None:
        self.objects, self.page_size = objects, page_size
        self.uploads: list[str] = []
        self.deletes: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token-1"
        path = urllib.parse.unquote(request.url.raw_path.decode().split("?")[0])
        params = request.url.params
        if request.method == "GET" and path.endswith("/b/bucket/o"):
            names = sorted(n for n in self.objects if n.startswith(params["prefix"]))
            start = int(params.get("pageToken", "0"))
            page: dict[str, object] = {
                "items": [{"name": n} for n in names[start : start + self.page_size]]
            }
            if start + self.page_size < len(names):
                page["nextPageToken"] = str(start + self.page_size)
            return httpx.Response(200, json=page)
        if request.method == "POST" and path.startswith("/upload/"):
            self.objects[params["name"]] = request.content
            self.uploads.append(params["name"])
            return httpx.Response(200, json={})
        name = path.split("/b/bucket/o/", 1)[1]
        if request.method == "DELETE":
            del self.objects[name]
            self.deletes.append(name)
            return httpx.Response(204)
        assert params["alt"] == "media"
        return httpx.Response(200, content=self.objects[name])

    def hub(self) -> storage.GcsHub:
        client = httpx.Client(transport=httpx.MockTransport(self.handle))
        return storage.GcsHub("bucket", "snapshot/", StaticTokens(), client)


def write(path: pathlib.Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_gcs_pull_downloads_every_parquet_file_across_pages(tmp_path: pathlib.Path) -> None:
    bucket = FakeBucket(
        {
            "snapshot/byma/candles.parquet": b"c",
            "snapshot/byma/_dlt_pipeline_state.parquet": b"s",
            "snapshot/yahoo/candles.parquet": b"y",
            "snapshot/notes.txt": b"ignored",
            "other/byma/candles.parquet": b"other prefix",
        }
    )
    bucket.hub().pull(tmp_path)
    files = {p.relative_to(tmp_path).as_posix(): p.read_bytes() for p in tmp_path.rglob("*.*")}
    assert files == {
        "byma/candles.parquet": b"c",
        "byma/_dlt_pipeline_state.parquet": b"s",
        "yahoo/candles.parquet": b"y",
    }


def test_gcs_pull_of_an_empty_bucket_leaves_the_directory_empty(tmp_path: pathlib.Path) -> None:
    FakeBucket({}).hub().pull(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_gcs_push_replaces_the_snapshot(tmp_path: pathlib.Path) -> None:
    bucket = FakeBucket({"snapshot/byma/old.parquet": b"old", "keep/x.parquet": b"x"})
    write(tmp_path / "byma" / "candles.parquet", b"new")
    bucket.hub().push(tmp_path, "Weekly update")
    assert bucket.uploads == ["snapshot/byma/candles.parquet"]
    assert bucket.deletes == ["snapshot/byma/old.parquet"]
    assert bucket.objects == {"snapshot/byma/candles.parquet": b"new", "keep/x.parquet": b"x"}


def test_cloud_run_job_passes_the_inputs_as_env_overrides() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"name": "operations/1"})

    name = "projects/p/locations/us-east1/jobs/openbyma-weekly"
    client = httpx.Client(transport=httpx.MockTransport(handle))
    job = storage.CloudRunJob(name, StaticTokens(), client)
    job.dispatch(storage.WorkflowInputs(sources="byma", recover_from="2026-11-02"))

    (request,) = requests
    assert str(request.url) == f"https://run.googleapis.com/v2/{name}:run"
    assert request.headers["Authorization"] == "Bearer token-1"
    assert json.loads(request.content) == {
        "overrides": {
            "containerOverrides": [
                {
                    "env": [
                        {"name": "SOURCES", "value": "byma"},
                        {"name": "RECOVER_FROM", "value": "2026-11-02"},
                        {"name": "RECOVER_TO", "value": ""},
                    ]
                }
            ]
        }
    }


def test_cloud_run_job_errors_answer_502(client: TestClient) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, request=request)

    http = httpx.Client(transport=httpx.MockTransport(handle))
    job = storage.CloudRunJob("projects/p/locations/r/jobs/j", StaticTokens(), http)
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[sync.get_dispatcher] = lambda: job
    response = client.post("/api/sync/workflow", json={})
    assert response.status_code == 502
    assert response.json()["detail"] == "run.googleapis.com answered HTTP 403"


def test_sync_status_on_google_cloud(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GCS_BUCKET", "openbyma-data")
    monkeypatch.setenv("WEEKLY_JOB", "projects/p/locations/r/jobs/j")
    get_settings.cache_clear()
    assert client.get("/api/sync").json()["dataset"] == "gs://openbyma-data/snapshot"
    assert client.get("/api/sync").json()["workflow_dispatch"] is True
    assert isinstance(storage.get_snapshot().remote, storage.GcsHub)
    assert isinstance(storage.get_dispatcher(), storage.CloudRunJob)


def test_gcs_wins_over_hugging_face(tmp_path: pathlib.Path) -> None:
    settings = Settings(data_dir=tmp_path, gcs_bucket="b", hf_dataset="user/data")
    assert sync.dataset_of(settings) == "gs://b/snapshot"
