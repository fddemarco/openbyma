"""Builds ``indicators`` from the dbt marts: run it after ``byma-candles`` and dbt."""

import functools
from collections.abc import Iterator
from typing import Any

import dlt
import polars as pl
import pyarrow as pa

from app import indicators, warehouse


@dlt.source(name="indicators")
def indicators_source(benchmark: str = "M", store: warehouse.Warehouse | None = None) -> Any:
    """``benchmark``: the index symbol beta and relative strength are measured against.

    Also writes ``signal_groups``: every voting indicator, its group of look-alikes and
    whether its vote is the one counted in ``signals_positive`` / ``_neutral`` / ``_negative``.
    """

    @functools.cache
    def built() -> pl.DataFrame:
        builder = indicators.IndicatorBuilder(
            store or warehouse.get_warehouse(), benchmark=benchmark
        )
        return builder.build()

    @dlt.resource(name="indicators", write_disposition="replace")
    def indicator_rows() -> Iterator[pa.Table]:
        yield built().to_arrow()

    @dlt.resource(
        name="signal_groups",
        write_disposition="replace",
        # Null for every lone indicator, so short histories would leave it untyped.
        columns={"correlation": {"data_type": "double", "nullable": True}},
    )
    def signal_groups() -> Iterator[list[dict[str, Any]]]:
        yield [group.row() for group in indicators.select(built())]

    return indicator_rows, signal_groups
