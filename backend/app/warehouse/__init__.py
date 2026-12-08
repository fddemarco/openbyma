"""The analytical warehouse: engine-agnostic queries, DuckDB as the engine today."""

import functools

from app.warehouse.duckdb_engine import (
    DuckDBEngine,
    close,
    cursor,
    export_parquet,
    get_connection,
    import_parquet,
)
from app.warehouse.query import QUERY_DIALECT, SQLEngine, SQLWarehouse, Warehouse, quote


@functools.cache
def get_warehouse() -> Warehouse:
    """FastAPI dependency; override it to serve the API from another engine."""
    return SQLWarehouse(DuckDBEngine())


__all__ = [
    "QUERY_DIALECT",
    "DuckDBEngine",
    "SQLEngine",
    "SQLWarehouse",
    "Warehouse",
    "close",
    "cursor",
    "export_parquet",
    "get_connection",
    "get_warehouse",
    "import_parquet",
    "quote",
]
