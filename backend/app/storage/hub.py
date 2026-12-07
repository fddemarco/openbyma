"""Where the warehouse snapshot lives: a private Hugging Face dataset of Parquet files."""

import logging
import pathlib
from typing import Protocol

import huggingface_hub
from huggingface_hub import errors

log = logging.getLogger(__name__)


class DatasetHub(Protocol):
    """Remote copy of the snapshot directory; tests pass a local fake."""

    def pull(self, directory: pathlib.Path) -> None: ...

    def push(self, directory: pathlib.Path, message: str) -> None: ...


class HuggingFaceHub:
    """A dataset repository on the Hugging Face Hub, always private.

    Yahoo's terms allow personal use only, so the repository is created
    private and a push refuses to write to a public one. After each push the
    history is squashed to one commit, so weekly snapshots don't pile up
    against the free storage quota.
    """

    def __init__(self, repo_id: str, token: str | None) -> None:
        self.repo_id = repo_id
        self.api = huggingface_hub.HfApi(token=token)

    def pull(self, directory: pathlib.Path) -> None:
        """Download the snapshot; nothing to do before the first push creates the dataset."""
        try:
            self.api.snapshot_download(
                repo_id=self.repo_id,
                repo_type="dataset",
                local_dir=directory,
                allow_patterns=["*.parquet"],
            )
        except errors.RepositoryNotFoundError:
            log.info("Dataset %s doesn't exist yet: starting from an empty warehouse", self.repo_id)

    def push(self, directory: pathlib.Path, message: str) -> None:
        self.api.create_repo(self.repo_id, repo_type="dataset", private=True, exist_ok=True)
        info = self.api.dataset_info(self.repo_id)
        if not info.private:
            raise RuntimeError(
                f"Dataset {self.repo_id} is public; make it private before pushing Yahoo data"
            )
        self.api.upload_folder(
            repo_id=self.repo_id,
            repo_type="dataset",
            folder_path=directory,
            allow_patterns=["*.parquet"],
            delete_patterns=["*.parquet"],
            commit_message=message,
        )
        self.api.super_squash_history(repo_id=self.repo_id, repo_type="dataset")
        log.info("Pushed the warehouse snapshot to %s", self.repo_id)
