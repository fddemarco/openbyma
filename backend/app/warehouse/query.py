"""Engine-agnostic read queries.

Queries are written once in portable SQL (``QUERY_DIALECT``) with named
``:params`` and transpiled by sqlglot to the engine's dialect. Supporting
another database means writing another ``SQLEngine``.
"""

import functools
from collections.abc import Mapping
from typing import Protocol

import polars as pl
import pydantic
import sqlglot
from sqlglot import exp

QUERY_DIALECT = "postgres"


class SQLEngine(Protocol):
    """A database the warehouse can run queries on."""

    dialect: str

    def fetch(self, sql: str, params: Mapping[str, object]) -> pl.DataFrame: ...


class Warehouse(Protocol):
    """Read access to the analytical data, as consumers see it."""

    def frame(self, query: str, **params: object) -> pl.DataFrame: ...

    def rows[M: pydantic.BaseModel](
        self, model: type[M], query: str, **params: object
    ) -> list[M]: ...

    def tables(self, schema: str) -> set[str]: ...


@functools.lru_cache(maxsize=256)
def transpile(query: str, dialect: str) -> str:
    return sqlglot.transpile(query, read=QUERY_DIALECT, write=dialect)[0]


def quote(*parts: str) -> str:
    """A quoted, possibly qualified identifier: ``quote("byma", "candles")``."""
    return ".".join(exp.to_identifier(p, quoted=True).sql(QUERY_DIALECT) for p in parts)


class SQLWarehouse:
    """``Warehouse`` over any ``SQLEngine``."""

    def __init__(self, engine: SQLEngine) -> None:
        self.engine = engine

    def frame(self, query: str, **params: object) -> pl.DataFrame:
        return self.engine.fetch(transpile(query, self.engine.dialect), params)

    def rows[M: pydantic.BaseModel](self, model: type[M], query: str, **params: object) -> list[M]:
        """Each result row validated into ``model``; columns map to fields by name."""
        frame = self.frame(query, **params)
        return [model.model_validate(row) for row in frame.iter_rows(named=True)]

    def tables(self, schema: str) -> set[str]:
        frame = self.frame(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = :schema",
            schema=schema,
        )
        return set(frame["table_name"].to_list())
