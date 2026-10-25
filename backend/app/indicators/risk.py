"""Tail and drawdown risk over rolling windows, measured with skfolio.

Every measure is a positive loss fraction (0.03 = a 3 % loss).
"""

import math

import numpy as np
import polars as pl
from skfolio import measures

from app.indicators import arrays

WINDOW = 60
DRAWDOWN_WINDOW = 252
MIN_DRAWDOWN_SAMPLES = 60
CONFIDENCE = 0.95
COLUMNS = (
    "var_95_60",
    "cvar_95_60",
    "cdar_95_60",
    "evar_95_60",
    "ulcer_index_60",
    "semi_deviation_60",
    "max_drawdown_252",
)


def risk(bars: pl.DataFrame) -> pl.DataFrame:
    returns = arrays.floats(bars["daily_return"])
    count = len(returns)
    results = {name: np.full(count, np.nan) for name in COLUMNS}
    for end in range(count):
        window = returns[max(0, end - WINDOW + 1) : end + 1]
        if len(window) == WINDOW and not np.isnan(window).any():
            drawdowns = measures.get_drawdowns(window, compounded=True)
            results["var_95_60"][end] = measures.value_at_risk(window, beta=CONFIDENCE)
            results["cvar_95_60"][end] = measures.cvar(window, beta=CONFIDENCE)
            results["evar_95_60"][end] = measures.evar(window, beta=CONFIDENCE)
            results["semi_deviation_60"][end] = measures.semi_deviation(window)
            results["cdar_95_60"][end] = measures.cdar(drawdowns, beta=CONFIDENCE)
            results["ulcer_index_60"][end] = measures.ulcer_index(drawdowns)
        results["max_drawdown_252"][end] = max_drawdown(
            returns[max(0, end - DRAWDOWN_WINDOW + 1) : end + 1]
        )
    return bars.with_columns(arrays.column(name, values) for name, values in results.items())


def max_drawdown(returns: arrays.FloatArray) -> float:
    """Largest peak-to-trough loss over the known returns (the first bar has none)."""
    known = returns[~np.isnan(returns)]
    if len(known) < MIN_DRAWDOWN_SAMPLES:
        return math.nan
    return float(measures.max_drawdown(measures.get_drawdowns(known, compounded=True)))
