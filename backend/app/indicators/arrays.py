"""numpy <-> polars glue for the array libraries (TA-Lib, arch, skfolio)."""

import dataclasses

import numpy as np
import numpy.typing as npt
import polars as pl

TRADING_DAYS = 252
FloatArray = npt.NDArray[np.float64]


@dataclasses.dataclass(frozen=True)
class Prices:
    """One ticker's OHLCV as contiguous float64 arrays, oldest bar first."""

    open: FloatArray
    high: FloatArray
    low: FloatArray
    close: FloatArray
    volume: FloatArray

    @classmethod
    def of(cls, bars: pl.DataFrame) -> "Prices":
        return cls(
            open=floats(bars["open"]),
            high=floats(bars["high"]),
            low=floats(bars["low"]),
            close=floats(bars["close"]),
            volume=floats(bars["volume"]),
        )


def floats(series: pl.Series) -> FloatArray:
    """A float64 array with nulls as NaN."""
    return np.ascontiguousarray(series.cast(pl.Float64).fill_null(np.nan).to_numpy())


def column(name: str, values: npt.NDArray[np.floating] | npt.NDArray[np.integer]) -> pl.Series:
    """A polars column from a library result; NaN (TA-Lib's warm-up marker) becomes null."""
    return pl.Series(name, values.astype(np.float64), dtype=pl.Float64, nan_to_null=True)
