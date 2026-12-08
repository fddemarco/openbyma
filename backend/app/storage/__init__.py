"""The warehouse snapshot: Parquet files in a private Hugging Face dataset."""

from app.config import get_settings
from app.storage.hub import DatasetHub, HuggingFaceHub
from app.storage.snapshot import Snapshot, SnapshotReport
from app.storage.workflow import GitHubActions, WorkflowDispatcher, WorkflowInputs


class StorageNotConfiguredError(RuntimeError):
    pass


def get_snapshot() -> Snapshot:
    """The snapshot configured by ``HF_DATASET`` / ``HF_TOKEN`` (FastAPI dependency)."""
    settings = get_settings()
    if not settings.hf_dataset:
        raise StorageNotConfiguredError("Set HF_DATASET (and HF_TOKEN) in .env")
    remote = HuggingFaceHub(settings.hf_dataset, settings.hf_token)
    return Snapshot(remote, settings.snapshot_dir(), settings.data_dir / "dlt")


def get_dispatcher() -> WorkflowDispatcher:
    """The weekly workflow, started with ``GITHUB_DISPATCH_TOKEN`` (FastAPI dependency)."""
    settings = get_settings()
    if not settings.github_dispatch_token:
        raise StorageNotConfiguredError("Set GITHUB_DISPATCH_TOKEN in .env to start the workflow")
    return GitHubActions(
        settings.github_repository, settings.github_workflow, settings.github_dispatch_token
    )


__all__ = [
    "DatasetHub",
    "GitHubActions",
    "HuggingFaceHub",
    "Snapshot",
    "SnapshotReport",
    "StorageNotConfiguredError",
    "WorkflowDispatcher",
    "WorkflowInputs",
    "get_dispatcher",
    "get_snapshot",
]
