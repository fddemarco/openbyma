"""Starts the weekly GitHub workflow by hand (``workflow_dispatch``), e.g. for a recovery run."""

import logging
from typing import Protocol

import httpx
import pydantic

log = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"


class WorkflowInputs(pydantic.BaseModel):
    """Inputs of ``.github/workflows/weekly.yml`` (all strings, as GitHub passes them)."""

    sources: str = "both"  # byma, yahoo or both
    recover_from: str = ""  # YYYY-MM-DD; empty: a regular incremental run
    recover_to: str = ""


class WorkflowDispatcher(Protocol):
    def dispatch(self, inputs: WorkflowInputs) -> None: ...


class GitHubActions:
    def __init__(
        self, repository: str, workflow: str, token: str, ref: str = "main", timeout: float = 20
    ) -> None:
        self.url = f"{GITHUB_API}/repos/{repository}/actions/workflows/{workflow}/dispatches"
        self.token, self.ref, self.timeout = token, ref, timeout

    def dispatch(self, inputs: WorkflowInputs) -> None:
        response = httpx.post(
            self.url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json={"ref": self.ref, "inputs": inputs.model_dump()},
            timeout=self.timeout,
        )
        response.raise_for_status()
        log.info("Started the weekly workflow with %s", inputs.model_dump())
