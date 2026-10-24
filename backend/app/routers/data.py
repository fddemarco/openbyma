"""Read-only browsing of the DuckDB warehouse."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.warehouse import Warehouse, get_warehouse, quote

router = APIRouter(prefix="/data", tags=["data"])


class Table(BaseModel):
    schema_name: str
    table_name: str
    row_count: int


class Column(BaseModel):
    name: str
    data_type: str


class TablePreview(BaseModel):
    columns: list[Column]
    rows: list[list[Any]]


class _TableRef(BaseModel):
    schema_name: str
    table_name: str

    def is_internal(self) -> bool:
        """dlt bookkeeping tables and staging schemas."""
        return self.table_name.startswith("_dlt") or self.schema_name.endswith("_staging")


class _Count(BaseModel):
    row_count: int


@router.get("/tables")
def list_tables(
    include_internal: bool = False, warehouse: Warehouse = Depends(get_warehouse)
) -> list[Table]:
    refs = warehouse.rows(
        _TableRef,
        """
        SELECT table_schema AS schema_name, table_name
        FROM information_schema.tables
        WHERE table_type = 'BASE TABLE' AND table_catalog = current_database()
        ORDER BY table_schema, table_name
        """,
    )
    visible = [r for r in refs if include_internal or not r.is_internal()]
    return [
        Table(
            schema_name=r.schema_name,
            table_name=r.table_name,
            row_count=warehouse.rows(
                _Count, f"SELECT count(*) AS row_count FROM {quote(r.schema_name, r.table_name)}"
            )[0].row_count,
        )
        for r in visible
    ]


@router.get("/tables/{schema_name}/{table_name}")
def preview_table(
    schema_name: str,
    table_name: str,
    limit: int = Query(100, ge=1, le=1000),
    warehouse: Warehouse = Depends(get_warehouse),
) -> TablePreview:
    if table_name not in warehouse.tables(schema_name):
        raise HTTPException(404, "Table not found")
    frame = warehouse.frame(
        f"SELECT * FROM {quote(schema_name, table_name)} LIMIT :limit", limit=limit
    )
    return TablePreview(
        columns=[Column(name=name, data_type=str(dtype)) for name, dtype in frame.schema.items()],
        rows=[list(r) for r in frame.rows()],
    )
