"""Read-only browsing of the DuckDB warehouse."""

from typing import Any

import fastapi
import pydantic

from app import warehouse

router = fastapi.APIRouter(prefix="/data", tags=["data"])


class Table(pydantic.BaseModel):
    schema_name: str
    table_name: str
    row_count: int


class Column(pydantic.BaseModel):
    name: str
    data_type: str


class TablePreview(pydantic.BaseModel):
    columns: list[Column]
    rows: list[list[Any]]


class _TableRef(pydantic.BaseModel):
    schema_name: str
    table_name: str

    def is_internal(self) -> bool:
        """dlt bookkeeping tables and staging schemas."""
        return self.table_name.startswith("_dlt") or self.schema_name.endswith("_staging")


class _Count(pydantic.BaseModel):
    row_count: int


def count_rows(store: warehouse.Warehouse, ref: _TableRef) -> int:
    table = warehouse.quote(ref.schema_name, ref.table_name)
    return store.rows(_Count, f"SELECT count(*) AS row_count FROM {table}")[0].row_count


@router.get("/tables")
def list_tables(
    include_internal: bool = False,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[Table]:
    refs = store.rows(
        _TableRef,
        """
        SELECT table_schema AS schema_name, table_name
        FROM information_schema.tables
        WHERE table_type = 'BASE TABLE' AND table_catalog = current_database()
        ORDER BY table_schema, table_name
        """,
    )
    visible = [ref for ref in refs if include_internal or not ref.is_internal()]
    return [
        Table(
            schema_name=ref.schema_name,
            table_name=ref.table_name,
            row_count=count_rows(store, ref),
        )
        for ref in visible
    ]


@router.get("/tables/{schema_name}/{table_name}")
def preview_table(
    schema_name: str,
    table_name: str,
    limit: int = fastapi.Query(100, ge=1, le=1000),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> TablePreview:
    if table_name not in store.tables(schema_name):
        raise fastapi.HTTPException(404, "Table not found")
    frame = store.frame(
        f"SELECT * FROM {warehouse.quote(schema_name, table_name)} LIMIT :limit", limit=limit
    )
    return TablePreview(
        columns=[Column(name=name, data_type=str(dtype)) for name, dtype in frame.schema.items()],
        rows=[list(row) for row in frame.rows()],
    )
