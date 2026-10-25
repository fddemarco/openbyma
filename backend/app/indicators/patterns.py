"""Candlestick patterns recognized by TA-Lib, summarized per bar."""

from collections.abc import Callable

import numpy as np
import numpy.typing as npt
import polars as pl
import talib

from app.indicators import arrays

PatternFunction = Callable[
    [arrays.FloatArray, arrays.FloatArray, arrays.FloatArray, arrays.FloatArray],
    npt.NDArray[np.int32],
]


def pattern_functions() -> dict[str, PatternFunction]:
    """Every TA-Lib ``CDL*`` function by its display name (``"Engulfing Pattern"``)."""
    names: list[str] = talib.get_function_groups()["Pattern Recognition"]
    functions: dict[str, PatternFunction] = {}
    for name in names:
        function: PatternFunction = getattr(talib, name)
        functions[display_name(name, function.__doc__)] = function
    return functions


def display_name(name: str, doc: str | None) -> str:
    """The title in a TA-Lib docstring, after the signatures: ``"Engulfing Pattern"``."""
    for line in (doc or "").splitlines():
        title = line.strip()
        if title and not title.startswith(name):
            return title.split(" (")[0]
    return name


PATTERNS = pattern_functions()


def patterns(bars: pl.DataFrame) -> pl.DataFrame:
    """Patterns that fired per bar, and ``cdl_score``: bullish minus bearish.

    TA-Lib answers +100 / -100 (+200 / -200 when confirmed) per bar.
    """
    prices = arrays.Prices.of(bars)
    count = len(prices.close)
    bullish: list[list[str]] = [[] for _ in range(count)]
    bearish: list[list[str]] = [[] for _ in range(count)]
    for name, function in PATTERNS.items():
        signals = function(prices.open, prices.high, prices.low, prices.close)
        for index in np.flatnonzero(signals > 0):
            bullish[index].append(name)
        for index in np.flatnonzero(signals < 0):
            bearish[index].append(name)
    return bars.with_columns(
        pl.Series("cdl_bullish", [", ".join(names) or None for names in bullish], pl.String),
        pl.Series("cdl_bearish", [", ".join(names) or None for names in bearish], pl.String),
        pl.Series(
            "cdl_score",
            [float(len(up) - len(down)) for up, down in zip(bullish, bearish, strict=True)],
            pl.Float64,
        ),
    )
