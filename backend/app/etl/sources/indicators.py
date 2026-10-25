"""Builds ``indicators`` from the dbt marts: run it after ``byma-candles`` and dbt."""

from collections.abc import Iterator
from typing import Any

import dlt
import pyarrow as pa

from app import indicators, warehouse


@dlt.source(name="indicators")
def indicators_source(benchmark: str = "M", store: warehouse.Warehouse | None = None) -> Any:
    """``benchmark``: the index symbol beta and relative strength are measured against."""

    @dlt.resource(name="indicators", write_disposition="replace")
    def indicator_rows() -> Iterator[pa.Table]:
        builder = indicators.IndicatorBuilder(
            store or warehouse.get_warehouse(), benchmark=benchmark
        )
        yield builder.build().to_arrow()

    return indicator_rows
