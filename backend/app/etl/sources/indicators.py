"""Builds ``indicators`` from the dbt marts: run it after ``byma-candles`` and dbt."""

import functools
from collections.abc import Iterator
from typing import Any

import dlt
import polars as pl
import pyarrow as pa

from app import indicators, warehouse


@dlt.source(name="indicators")
def indicators_source(
    benchmark: str = "M",
    horizons: list[int] | None = None,
    method: str = indicators.SignalMethod.standard.value,
    significance: float = indicators.SIGNIFICANCE,
    store: warehouse.Warehouse | None = None,
) -> Any:
    """``benchmark``: the index symbol beta and relative strength are measured against.

    ``horizons`` (bars, default 20, 50, 200), ``method`` (``standard`` or ``statistical``)
    and ``significance`` (the z the statistical method needs) shape the signal counts:
    ``signals_positive`` / ``_neutral`` / ``_negative`` use ``method``. Also writes
    ``signal_groups`` (every voting indicator, its grain, group and whether it is counted)
    and ``signal_counts`` (counts per bar and horizon), both for each method.
    """
    settings = indicators.SignalSettings(
        horizons=horizons or list(indicators.DEFAULT_HORIZONS),
        method=indicators.SignalMethod(method),
        significance=significance,
    )
    per_method = [
        settings.model_copy(update={"method": choice}) for choice in indicators.SignalMethod
    ]

    @functools.cache
    def built() -> pl.DataFrame:
        builder = indicators.IndicatorBuilder(
            store or warehouse.get_warehouse(), benchmark=benchmark, signals=settings
        )
        return builder.build()

    @functools.cache
    def groups() -> list[tuple[indicators.SignalSettings, list[indicators.SignalGroup]]]:
        return [(choice, indicators.select(built(), choice)) for choice in per_method]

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
        yield [group.row() for _, chosen in groups() for group in chosen]

    @dlt.resource(name="signal_counts", write_disposition="replace")
    def signal_counts() -> Iterator[pa.Table]:
        for choice, chosen in groups():
            counts = indicators.horizon_counts(built(), chosen, choice)
            if not counts.is_empty():
                yield counts.to_arrow()

    return indicator_rows, signal_groups, signal_counts
