"""DuckDB engine on the one shared connection.

DuckDB allows a single read-write process per database file. Everything in
this process (API reads, dlt loads, dbt runs) must go through this connection;
never call ``duckdb.connect()`` on the warehouse elsewhere.
"""

import pathlib
import threading
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager

import duckdb
import polars as pl

from app.config import get_settings

_lock = threading.Lock()
_connection: duckdb.DuckDBPyConnection | None = None


def get_connection() -> duckdb.DuckDBPyConnection:
    """The shared connection (also handed to dlt as its destination)."""
    global _connection
    with _lock:
        if _connection is None:
            _connection = duckdb.connect(str(get_settings().duckdb_path()))
        return _connection


@contextmanager
def cursor() -> Generator[duckdb.DuckDBPyConnection]:
    """A cursor on the shared connection; cursors are not thread-safe, connections are."""
    duck_cursor = get_connection().cursor()
    try:
        yield duck_cursor
    finally:
        duck_cursor.close()


def close() -> None:
    global _connection
    with _lock:
        if _connection is not None:
            _connection.close()
            _connection = None


class DuckDBEngine:
    """``SQLEngine`` for DuckDB."""

    dialect = "duckdb"

    def fetch(self, sql: str, params: Mapping[str, object]) -> pl.DataFrame:
        with cursor() as duck_cursor:
            return duck_cursor.sql(sql, params=dict(params)).pl()


SYSTEM_SCHEMAS = ("main", "information_schema", "pg_catalog")


def export_parquet(directory: pathlib.Path, schemas: Sequence[str] = ()) -> list[pathlib.Path]:
    """Write every base table (views are rebuilt by dbt) to ``directory/<schema>/<table>.parquet``.

    ``schemas`` empty means every user schema. dlt's own tables (``_dlt_*``) are
    included: they carry the incremental cursors.
    """
    written: list[pathlib.Path] = []
    with cursor() as duck_cursor:
        tables = duck_cursor.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_type = 'BASE TABLE' AND table_catalog = current_database() "
            "ORDER BY 1, 2"
        ).fetchall()
        for schema, table in tables:
            if schema in SYSTEM_SCHEMAS or (schemas and schema not in schemas):
                continue
            target = directory / schema / f"{table}.parquet"
            target.parent.mkdir(parents=True, exist_ok=True)
            duck_cursor.execute(
                f'COPY "{schema}"."{table}" TO \'{target}\' (FORMAT parquet, COMPRESSION zstd)'
            )
            written.append(target)
    return written


def import_parquet(directory: pathlib.Path) -> list[str]:
    """Replace each ``<schema>.<table>`` with ``directory/<schema>/<table>.parquet``."""
    loaded: list[str] = []
    with cursor() as duck_cursor:
        for path in sorted(directory.glob("*/*.parquet")):
            schema, table = path.parent.name, path.stem
            duck_cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            duck_cursor.execute(
                f'CREATE OR REPLACE TABLE "{schema}"."{table}" AS '
                "SELECT * FROM read_parquet($path)",
                {"path": str(path)},
            )
            loaded.append(f"{schema}.{table}")
    return loaded
