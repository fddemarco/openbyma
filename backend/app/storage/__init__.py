"""The warehouse snapshot (Parquet files in a private GCS bucket or Hugging Face dataset) and
the weekly job that refreshes it (a Cloud Run job, or the GitHub workflow)."""

from app.config import get_settings
from app.storage.gcp import CloudRunJob, GcsHub, GoogleCredentials, TokenSource
from app.storage.hub import DatasetHub, HuggingFaceHub
from app.storage.snapshot import Snapshot, SnapshotReport
from app.storage.workflow import GitHubActions, WorkflowDispatcher, WorkflowInputs


class StorageNotConfiguredError(RuntimeError):
    pass


def get_snapshot() -> Snapshot:
    """The snapshot in ``GCS_BUCKET``, else in ``HF_DATASET`` (FastAPI dependency)."""
    settings = get_settings()
    remote: DatasetHub
    if settings.gcs_bucket:
        remote = GcsHub(settings.gcs_bucket, settings.gcs_prefix, GoogleCredentials())
    elif settings.hf_dataset:
        remote = HuggingFaceHub(settings.hf_dataset, settings.hf_token)
    else:
        raise StorageNotConfiguredError("Set GCS_BUCKET (or HF_DATASET and HF_TOKEN) in .env")
    return Snapshot(remote, settings.snapshot_dir(), settings.data_dir / "dlt")


def get_dispatcher() -> WorkflowDispatcher:
    """The weekly Cloud Run job (``WEEKLY_JOB``), else the GitHub workflow (FastAPI dependency)."""
    settings = get_settings()
    if settings.weekly_job:
        return CloudRunJob(settings.weekly_job, GoogleCredentials())
    if not settings.github_dispatch_token:
        raise StorageNotConfiguredError(
            "Set WEEKLY_JOB (or GITHUB_DISPATCH_TOKEN) in .env to start the weekly job"
        )
    return GitHubActions(
        settings.github_repository, settings.github_workflow, settings.github_dispatch_token
    )


__all__ = [
    "CloudRunJob",
    "DatasetHub",
    "GcsHub",
    "GitHubActions",
    "GoogleCredentials",
    "HuggingFaceHub",
    "Snapshot",
    "SnapshotReport",
    "StorageNotConfiguredError",
    "TokenSource",
    "WorkflowDispatcher",
    "WorkflowInputs",
    "get_dispatcher",
    "get_snapshot",
]
