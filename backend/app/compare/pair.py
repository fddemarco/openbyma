"""Statistics of a pair of tickers: ratio bands, z-score, cointegration, correlation, beta."""

import logging
import math
import warnings

import numpy as np
import polars as pl
from arch import unitroot
from arch.utility import exceptions

from app.compare import models
from app.indicators import arrays

log = logging.getLogger(__name__)

BAND_WIDTH = 2.0
# Engle-Granger and the AR(1) half-life need enough shared days to mean anything.
MIN_FIT_OBSERVATIONS = 30


def finite_or_none(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return float(value)


def with_ratio_bands(frame: pl.DataFrame, window: int) -> pl.DataFrame:
    """Rolling ratio statistics and return co-movement; needs ``first`` and ``second``."""
    ratio = pl.col("ratio")
    mean = ratio.rolling_mean(window)
    deviation = ratio.rolling_std(window)
    first_return = pl.col("first").pct_change()
    second_return = pl.col("second").pct_change()
    return (
        frame.with_columns((pl.col("first") / pl.col("second")).alias("ratio"))
        .with_columns(
            mean.alias("ratio_mean"),
            (mean + BAND_WIDTH * deviation).alias("ratio_upper"),
            (mean - BAND_WIDTH * deviation).alias("ratio_lower"),
            (ratio / mean - 1).alias("gap"),
            pl.when(deviation > 0).then((ratio - mean) / deviation).alias("zscore"),
            pl.rolling_corr(first_return, second_return, window_size=window).alias("correlation"),
            (
                pl.rolling_cov(first_return, second_return, window_size=window)
                / second_return.rolling_var(window)
            ).alias("beta"),
        )
        .with_columns(pl.col(name).fill_nan(None) for name in ("zscore", "correlation", "beta"))
    )


def hedge_fit(log_first: arrays.FloatArray, log_second: arrays.FloatArray) -> tuple[float, float]:
    """Least-squares slope and intercept of log first on log second."""
    slope, intercept = np.polyfit(log_second, log_first, 1)
    return float(slope), float(intercept)


def half_life(residual: arrays.FloatArray) -> float | None:
    """Bars for an AR(1) residual to close half its gap: change = a + b x previous level."""
    previous, change = residual[:-1], np.diff(residual)
    if np.ptp(previous) == 0:
        return None
    slope = float(np.polyfit(previous, change, 1)[0])
    if not -1 < slope < 0:
        return None
    return -math.log(2) / math.log(1 + slope)


def cointegration_pvalue(
    log_first: arrays.FloatArray, log_second: arrays.FloatArray
) -> float | None:
    """Engle-Granger p-value (null: no cointegration)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            result = unitroot.engle_granger(log_first, log_second, trend="c")
        except (exceptions.InfeasibleTestException, ValueError) as error:
            log.debug("Engle-Granger failed: %s", error)
            return None
    return finite_or_none(float(result.pvalue))


def ratio_change(ratios: list[float], bars: int) -> float | None:
    if len(ratios) <= bars or ratios[-1 - bars] == 0:
        return None
    return ratios[-1] / ratios[-1 - bars] - 1


def last_value(frame: pl.DataFrame, column: str) -> float | None:
    values = frame[column].drop_nulls()
    return finite_or_none(values[-1]) if len(values) else None


class PairFit:
    """Whole-period fits on the log prices of a pair."""

    def __init__(self, first: arrays.FloatArray, second: arrays.FloatArray) -> None:
        self.log_first, self.log_second = np.log(first), np.log(second)
        self.enough = len(first) >= MIN_FIT_OBSERVATIONS and np.ptp(self.log_second) > 0
        self.hedge_ratio: float | None = None
        self.intercept: float | None = None
        self.residual: arrays.FloatArray | None = None
        if self.enough:
            self.hedge_ratio, self.intercept = hedge_fit(self.log_first, self.log_second)
            self.residual = self.log_first - self.hedge_ratio * self.log_second - self.intercept

    def spread_zscore(self) -> float | None:
        if self.residual is None:
            return None
        deviation = float(np.std(self.residual, ddof=1))
        return float(self.residual[-1]) / deviation if deviation > 0 else None

    def half_life(self) -> float | None:
        return half_life(self.residual) if self.residual is not None else None

    def cointegration_pvalue(self) -> float | None:
        return cointegration_pvalue(self.log_first, self.log_second) if self.enough else None


def returns_moments(frame: pl.DataFrame) -> tuple[float | None, float | None]:
    """Correlation and beta (first on second) of daily returns over the whole period."""
    returns = frame.select(
        pl.col("first").pct_change().alias("first"),
        pl.col("second").pct_change().alias("second"),
    ).drop_nulls()
    if returns.height < 3:
        return None, None
    first, second = returns["first"].to_numpy(), returns["second"].to_numpy()
    variance = float(np.var(second, ddof=1))
    if variance == 0 or np.var(first) == 0:
        return None, None
    correlation = float(np.corrcoef(first, second)[0, 1])
    beta = float(np.cov(first, second, ddof=1)[0, 1]) / variance
    return finite_or_none(correlation), finite_or_none(beta)


def analyse(prices: pl.DataFrame, window: int) -> tuple[models.PairStats, list[models.PairPoint]]:
    """``prices``: ``trade_date``, ``first``, ``second`` on the days both traded, in order."""
    if prices.is_empty():
        return empty_stats(), []
    frame = with_ratio_bands(prices, window)
    fit = PairFit(frame["first"].to_numpy(), frame["second"].to_numpy())
    spread = (
        pl.Series("spread", fit.residual)
        if fit.residual is not None
        else pl.Series("spread", [None] * frame.height, dtype=pl.Float64)
    )
    base_first, base_second = frame["first"][0], frame["second"][0]
    frame = frame.with_columns(
        spread,
        (pl.col("first") / base_first * 100).alias("first_rebased"),
        (pl.col("second") / base_second * 100).alias("second_rebased"),
    )
    correlation, beta = returns_moments(frame)
    ratios = frame["ratio"].to_list()
    gaps = frame["gap"].drop_nulls()
    stats = models.PairStats(
        observations=frame.height,
        ratio=finite_or_none(ratios[-1]),
        ratio_mean=last_value(frame, "ratio_mean"),
        gap=last_value(frame, "gap"),
        typical_gap=finite_or_none(float(np.mean(np.abs(gaps.to_numpy())))) if len(gaps) else None,
        zscore=last_value(frame, "zscore"),
        correlation=correlation,
        beta=beta,
        hedge_ratio=fit.hedge_ratio,
        intercept=fit.intercept,
        spread_zscore=fit.spread_zscore(),
        half_life=fit.half_life(),
        cointegration_pvalue=fit.cointegration_pvalue(),
        relative_strength_20=ratio_change(ratios, 20),
        relative_strength_60=ratio_change(ratios, 60),
    )
    points = [
        models.PairPoint(
            trade_date=row["trade_date"],
            first=row["first_rebased"],
            second=row["second_rebased"],
            ratio=row["ratio"],
            ratio_mean=row["ratio_mean"],
            ratio_upper=row["ratio_upper"],
            ratio_lower=row["ratio_lower"],
            gap=row["gap"],
            zscore=row["zscore"],
            spread=row["spread"],
            correlation=row["correlation"],
            beta=row["beta"],
        )
        for row in frame.iter_rows(named=True)
    ]
    return stats, points


def empty_stats() -> models.PairStats:
    return models.PairStats(
        observations=0,
        ratio=None,
        ratio_mean=None,
        gap=None,
        typical_gap=None,
        zscore=None,
        correlation=None,
        beta=None,
        hedge_ratio=None,
        intercept=None,
        spread_zscore=None,
        half_life=None,
        cointegration_pvalue=None,
        relative_strength_20=None,
        relative_strength_60=None,
    )
