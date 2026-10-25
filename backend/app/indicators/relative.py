"""Performance relative to the benchmark index, and return-distribution statistics."""

import math

import polars as pl

from app.indicators import arrays

WINDOW = 60
MIN_SAMPLES = 40


def relative(bars: pl.DataFrame) -> pl.DataFrame:
    """Needs ``benchmark_level``: the index level on each traded day, null when not comparable."""
    returns = pl.col("daily_return")
    benchmark = pl.col("benchmark_level")
    downside = pl.when(returns < 0).then(returns).otherwise(0.0).pow(2).rolling_mean(WINDOW).sqrt()
    return (
        bars.with_columns(
            # Index move over the same span as the ticker's return (since its previous traded day).
            (benchmark / benchmark.shift(1) - 1).alias("benchmark_return"),
        )
        .with_columns(
            beta(returns, pl.col("benchmark_return")).alias("beta_60"),
            correlation(returns, pl.col("benchmark_return")).alias("corr_60"),
            (
                pl.col("close") / pl.col("close").shift(WINDOW)
                - benchmark / benchmark.shift(WINDOW)
            ).alias("rel_strength_60"),
            pl.when(returns.rolling_std(WINDOW) > 0)
            .then(
                returns.rolling_mean(WINDOW)
                / returns.rolling_std(WINDOW)
                * math.sqrt(arrays.TRADING_DAYS)
            )
            .alias("sharpe_60"),
            pl.when(downside > 0)
            .then(returns.rolling_mean(WINDOW) / downside * math.sqrt(arrays.TRADING_DAYS))
            .alias("sortino_60"),
            returns.rolling_skew(WINDOW).alias("skew_60"),
            returns.rolling_kurtosis(WINDOW).alias("kurtosis_60"),
            (pl.col("close") / pl.col("close").cum_max() - 1).alias("drawdown"),
        )
        .drop("benchmark_level")
    )


def paired_moments(first: pl.Expr, second: pl.Expr) -> tuple[pl.Expr, pl.Expr, pl.Expr, pl.Expr]:
    """Rolling covariance, both variances and the pair count over rows where both are known."""
    both = first.is_not_null() & second.is_not_null()
    left = pl.when(both).then(first).otherwise(0.0)
    right = pl.when(both).then(second).otherwise(0.0)
    count = both.cast(pl.Float64).rolling_sum(WINDOW)
    sum_left, sum_right = left.rolling_sum(WINDOW), right.rolling_sum(WINDOW)
    covariance = ((left * right).rolling_sum(WINDOW) - sum_left * sum_right / count) / (count - 1)
    variance_left = (left.pow(2).rolling_sum(WINDOW) - sum_left.pow(2) / count) / (count - 1)
    variance_right = (right.pow(2).rolling_sum(WINDOW) - sum_right.pow(2) / count) / (count - 1)
    return covariance, variance_left, variance_right, count


def beta(returns: pl.Expr, benchmark: pl.Expr) -> pl.Expr:
    covariance, _, benchmark_variance, count = paired_moments(returns, benchmark)
    return pl.when((count >= MIN_SAMPLES) & (benchmark_variance > 0)).then(
        covariance / benchmark_variance
    )


def correlation(returns: pl.Expr, benchmark: pl.Expr) -> pl.Expr:
    covariance, variance, benchmark_variance, count = paired_moments(returns, benchmark)
    return pl.when((count >= MIN_SAMPLES) & (variance > 0) & (benchmark_variance > 0)).then(
        covariance / (variance * benchmark_variance).sqrt()
    )
