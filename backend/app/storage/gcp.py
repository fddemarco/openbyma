"""Google Cloud: the warehouse snapshot in a GCS bucket, and the Cloud Run jobs (weekly, runs).

Both talk to Google's REST APIs with an access token from Application Default
Credentials: the service account on Cloud Run, ``gcloud auth application-default
login`` on a laptop.
"""

import logging
import pathlib
import urllib.parse
from typing import Protocol

import google.auth
import google.auth.credentials
import google.auth.transport.requests
import httpx

from app.storage import workflow

log = logging.getLogger(__name__)

STORAGE_API = "https://storage.googleapis.com/storage/v1"
UPLOAD_API = "https://storage.googleapis.com/upload/storage/v1"
RUN_API = "https://run.googleapis.com/v2"
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


class TokenSource(Protocol):
    def token(self) -> str: ...


class GoogleCredentials:
    """Access tokens from Application Default Credentials, refreshed when they expire."""

    def __init__(self) -> None:
        self.credentials: google.auth.credentials.Credentials | None = None

    def token(self) -> str:
        if self.credentials is None:
            self.credentials, _ = google.auth.default(scopes=SCOPES)
        if not self.credentials.valid:
            self.credentials.refresh(google.auth.transport.requests.Request())
        token = self.credentials.token
        if not token:
            raise RuntimeError("Google credentials returned no access token")
        return token


def authorized(tokens: TokenSource) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens.token()}"}


def object_url(bucket: str, name: str) -> str:
    return f"{STORAGE_API}/b/{bucket}/o/{urllib.parse.quote(name, safe='')}"


class GcsHub:
    """The snapshot as ``<prefix>/<schema>/<table>.parquet`` objects in a private bucket.

    The bucket is versioned (see infra/gcp), so a push that replaces the
    snapshot keeps the previous one as noncurrent versions.
    """

    def __init__(
        self,
        bucket: str,
        prefix: str,
        tokens: TokenSource,
        client: httpx.Client | None = None,
    ) -> None:
        self.bucket, self.prefix, self.tokens = bucket, prefix.strip("/"), tokens
        self.client = client or httpx.Client(timeout=120)

    def remote_names(self) -> list[str]:
        names: list[str] = []
        params = {"prefix": f"{self.prefix}/", "fields": "items(name),nextPageToken"}
        while True:
            response = self.client.get(
                f"{STORAGE_API}/b/{self.bucket}/o", params=params, headers=authorized(self.tokens)
            )
            response.raise_for_status()
            page = response.json()
            names += [item["name"] for item in page.get("items", [])]
            if not page.get("nextPageToken"):
                return names
            params["pageToken"] = page["nextPageToken"]

    def pull(self, directory: pathlib.Path) -> None:
        """Download every Parquet file; an empty prefix means nothing was published yet."""
        names = [name for name in self.remote_names() if name.endswith(".parquet")]
        if not names:
            log.info("gs://%s/%s is empty: starting from an empty warehouse", *self.location())
        for name in names:
            target = directory / name.removeprefix(f"{self.prefix}/")
            target.parent.mkdir(parents=True, exist_ok=True)
            response = self.client.get(
                object_url(self.bucket, name),
                params={"alt": "media"},
                headers=authorized(self.tokens),
            )
            response.raise_for_status()
            target.write_bytes(response.content)

    def push(self, directory: pathlib.Path, message: str) -> None:
        """Upload every Parquet file, then delete the objects of tables that are gone."""
        uploaded: set[str] = set()
        for path in sorted(directory.glob("*/*.parquet")):
            name = f"{self.prefix}/{path.relative_to(directory).as_posix()}"
            response = self.client.post(
                f"{UPLOAD_API}/b/{self.bucket}/o",
                params={"uploadType": "media", "name": name},
                headers={**authorized(self.tokens), "Content-Type": "application/octet-stream"},
                content=path.read_bytes(),
            )
            response.raise_for_status()
            uploaded.add(name)
        for name in set(self.remote_names()) - uploaded:
            response = self.client.delete(
                object_url(self.bucket, name), headers=authorized(self.tokens)
            )
            response.raise_for_status()
        log.info("Pushed the warehouse snapshot to gs://%s/%s (%s)", *self.location(), message)

    def location(self) -> tuple[str, str]:
        return self.bucket, self.prefix


class CloudRunJob:
    """Starts a Cloud Run job's executions, with argument or environment overrides, and lists
    the ones still running.

    ``name`` is the job's resource name, ``projects/<project>/locations/<region>/jobs/<job>``.
    """

    def __init__(self, name: str, tokens: TokenSource, client: httpx.Client | None = None) -> None:
        self.name, self.tokens = name, tokens
        self.client = client or httpx.Client(timeout=20)

    def start(self, args: list[str] | None = None, env: dict[str, str] | None = None) -> str:
        """Start an execution; returns its resource name (empty if Google didn't say)."""
        container: dict[str, object] = {}
        if args is not None:
            container["args"] = args
        if env is not None:
            container["env"] = [{"name": key, "value": value} for key, value in env.items()]
        response = self.client.post(
            f"{RUN_API}/{self.name}:run",
            headers=authorized(self.tokens),
            json={"overrides": {"containerOverrides": [container]}},
        )
        response.raise_for_status()
        execution = str(response.json().get("metadata", {}).get("name", ""))
        log.info("Started %s (%s)", execution or self.name, args or env)
        return execution

    def dispatch(self, inputs: workflow.WorkflowInputs) -> None:
        self.start(env={key.upper(): value for key, value in inputs.model_dump().items()})

    def active_executions(self) -> list[str]:
        """Executions not finished yet (an execution gets a completion time when it ends)."""
        active: list[str] = []
        params = {"pageSize": "100"}
        while True:
            response = self.client.get(
                f"{RUN_API}/{self.name}/executions", params=params, headers=authorized(self.tokens)
            )
            response.raise_for_status()
            page = response.json()
            active += [
                str(execution["name"])
                for execution in page.get("executions", [])
                if not execution.get("completionTime")
            ]
            if not page.get("nextPageToken"):
                return active
            params["pageToken"] = page["nextPageToken"]
