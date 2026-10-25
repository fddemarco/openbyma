"""Mean reversion: distance from the mean, serial dependence and persistence."""

import math

import polars as pl

HURST_WINDOW = 100
HURST_HORIZONS = (1, 2, 4, 8)


def mean_reversion(bars: pl.DataFrame) -> pl.DataFrame:
    """Needs ``log_return`` (volatility) and ``vwap_20`` (volume)."""
    returns = pl.col("log_return")
    log_close = pl.col("close").log()
    deviation = pl.col("close").rolling_std(20)
    lagged_level = log_close.shift(1)
    level_change = log_close.diff()
    # AR(1) slope of the level change on the lagged level (the Ornstein-Uhlenbeck fit).
    ar_slope = pl.rolling_cov(
        level_change, lagged_level, window_size=60
    ) / lagged_level.rolling_var(60)
    return bars.with_columns(
        pl.when(deviation > 0)
        .then((pl.col("close") - pl.col("close").rolling_mean(20)) / deviation)
        .alias("zscore_20"),
        (pl.col("close") / pl.col("vwap_20") - 1).alias("dist_vwap_20"),
        pl.rolling_corr(returns, returns.shift(1), window_size=60).alias("autocorr_1_60"),
        (returns.rolling_sum(5).rolling_var(60) / (5 * returns.rolling_var(60))).alias(
            "variance_ratio_5_60"
        ),
        pl.when(ar_slope < 0).then(-math.log(2) / (1 + ar_slope).log()).alias("half_life_60"),
        hurst(returns).alias("hurst_100"),
    )


def hurst(returns: pl.Expr) -> pl.Expr:
    """Hurst exponent from how return variance scales with the horizon.

    Var(q-bar return) ~ q^(2H): H is half the slope of log variance on log q,
    fitted over ``HURST_HORIZONS``. 0.5 is a random walk, below it mean reverting,
    above it trending.
    """
    logs = [math.log(horizon) for horizon in HURST_HORIZONS]
    center = sum(logs) / len(logs)
    spread = sum((value - center) ** 2 for value in logs)
    log_variances = [
        returns.rolling_sum(horizon).rolling_var(HURST_WINDOW).log() for horizon in HURST_HORIZONS
    ]
    slope = pl.sum_horizontal(
        (value - center) * variance for value, variance in zip(logs, log_variances, strict=True)
    )
    return pl.when(pl.all_horizontal(variance.is_not_null() for variance in log_variances)).then(
        slope / spread / 2
    )
