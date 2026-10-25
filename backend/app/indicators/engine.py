"""Applies every indicator family to each ticker's traded bars."""

import logging
from collections.abc import Callable

import polars as pl

from app.indicators import (
    econometrics,
    mean_reversion,
    models,
    momentum,
    patterns,
    regime,
    relative,
    risk,
    trend,
    volatility,
    volume,
)

log = logging.getLogger(__name__)

# Shorter series give almost nothing but warm-up nulls.
MIN_BARS = 20
# Order matters: later families read columns of earlier ones.
FAMILIES: tuple[Callable[[pl.DataFrame], pl.DataFrame], ...] = (
    trend.trend,
    momentum.momentum,
    volatility.volatility,
    volume.volume,
    mean_reversion.mean_reversion,
    regime.regime,
    relative.relative,
    risk.risk,
    econometrics.econometrics,
    patterns.patterns,
)
COLUMNS = tuple(models.IndicatorBar.model_fields)
SCHEMA = pl.Schema(
    {
        name: pl.Date
        if name == "trade_date"
        else pl.String
        if name in models.TEXT_COLUMNS
        else pl.Float64
        for name in COLUMNS
    }
)
INPUT_COLUMNS = (
    "symbol",
    "settlement",
    "currency",
    "panel",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "turnover",
    "daily_return",
    "benchmark_level",
)


def compute(bars: pl.DataFrame) -> pl.DataFrame:
    """Every indicator for ``bars`` (``INPUT_COLUMNS``, traded days only), one row per bar.

    ``benchmark_level`` is the index level on the bar's date, null where the ticker is
    not comparable with the index. Tickers with fewer than ``MIN_BARS`` bars are left out.
    """
    frames: list[pl.DataFrame] = []
    skipped: list[str] = []
    ordered = bars.select(INPUT_COLUMNS).sort("symbol", "settlement", "trade_date")
    for ticker in ordered.partition_by("symbol", "settlement", maintain_order=True):
        if ticker.height < MIN_BARS:
            skipped.append(f"{ticker['symbol'][0]} {ticker['settlement'][0]}")
            continue
        for family in FAMILIES:
            ticker = family(ticker)
        frames.append(ticker)
    if skipped:
        log.info(
            "Indicators skipped %s ticker(s) with fewer than %s traded bars: %s",
            len(skipped),
            MIN_BARS,
            ", ".join(skipped),
        )
    log.info("Indicators computed for %s ticker(s)", len(frames))
    if not frames:
        return SCHEMA.to_frame()
    result = pl.concat(frames, how="vertical_relaxed").select(COLUMNS).cast(SCHEMA)
    floats = [name for name, dtype in SCHEMA.items() if dtype == pl.Float64]
    # Divisions by zero and logs of zero become null, like TA-Lib's warm-up NaN.
    return result.with_columns(
        pl.when(pl.col(name).is_finite()).then(pl.col(name)).alias(name) for name in floats
    )
