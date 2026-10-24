"""DuckDB engine on the one shared connection.

DuckDB allows a single read-write process per database file. Everything in
this process (API reads, dlt loads, dbt runs) must go through this connection;
never call ``duckdb.connect()`` on the warehouse elsewhere.
"""

import threading
from collections.abc import Generator, Mapping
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
