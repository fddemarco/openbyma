"""Moves the warehouse between this machine and the dataset hub as Parquet files.

The weekly GitHub workflow restores the snapshot, runs the pipelines and
publishes it again; the local app restores it to see the new data. The
snapshot includes dlt's state tables, so incremental cursors travel with it.
"""

import logging
import pathlib
import shutil

import pydantic

from app import etl, warehouse
from app.storage import hub

log = logging.getLogger(__name__)


class SnapshotReport(pydantic.BaseModel):
    tables: list[str]


class Snapshot:
    def __init__(
        self, remote: hub.DatasetHub, directory: pathlib.Path, dlt_dir: pathlib.Path
    ) -> None:
        self.remote, self.directory, self.dlt_dir = remote, directory, dlt_dir

    def reset_directory(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)
        self.directory.mkdir(parents=True)

    def restore(self) -> SnapshotReport:
        """Replace the local warehouse tables with the published snapshot."""
        with etl.exclusive():
            self.reset_directory()
            self.remote.pull(self.directory)
            tables = warehouse.import_parquet(self.directory)
            # dlt's local working state would shadow the cursors just imported:
            # without it, the next run restores them from the warehouse tables.
            shutil.rmtree(self.dlt_dir, ignore_errors=True)
        log.info("Restored %d table(s) from the snapshot", len(tables))
        return SnapshotReport(tables=tables)

    def publish(self, message: str) -> SnapshotReport:
        """Export every warehouse table and replace the published snapshot with it."""
        with etl.exclusive():
            self.reset_directory()
            paths = warehouse.export_parquet(self.directory)
            self.remote.push(self.directory, message)
        tables = [f"{path.parent.name}.{path.stem}" for path in paths]
        log.info("Published %d table(s)", len(tables))
        return SnapshotReport(tables=tables)
