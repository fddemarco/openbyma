"""Market regime: trending vs ranging, calm vs volatile."""

import math

import polars as pl
import talib

from app.indicators import arrays, models

TRENDING_ADX = 25
LOW_VOLATILITY_PERCENTILE = 0.2
HIGH_VOLATILITY_PERCENTILE = 0.8


def regime(bars: pl.DataFrame) -> pl.DataFrame:
    """Needs the trend (ADX, DI, SMA 50) and volatility (``vol_cc_20``) columns."""
    prices = arrays.Prices.of(bars)
    true_range = arrays.column("true_range", talib.TRANGE(prices.high, prices.low, prices.close))
    path = pl.col("close").diff().abs().rolling_sum(10)
    range_14 = pl.col("high").rolling_max(14) - pl.col("low").rolling_min(14)
    volatility = pl.col("vol_cc_20")
    rank = volatility.rolling_rank(252, min_samples=120)
    ranked = volatility.is_not_null().cast(pl.Int32).rolling_sum(252, min_samples=120)
    adx, plus_di, minus_di = pl.col("adx_14"), pl.col("plus_di_14"), pl.col("minus_di_14")
    above, below = pl.col("close") > pl.col("sma_50"), pl.col("close") < pl.col("sma_50")
    return (
        bars.with_columns(true_range)
        .with_columns(
            pl.when(path > 0)
            .then((pl.col("close") - pl.col("close").shift(10)).abs() / path)
            .alias("efficiency_ratio_10"),
            pl.when(range_14 > 0)
            .then(100 * (pl.col("true_range").rolling_sum(14) / range_14).log10() / math.log10(14))
            .alias("choppiness_14"),
            pl.when(ranked > 1).then((rank - 1) / (ranked - 1)).alias("vol_regime_pctile"),
        )
        .with_columns(
            pl.when(adx.is_null() | pl.col("sma_50").is_null())
            .then(None)
            .when((adx >= TRENDING_ADX) & (plus_di > minus_di) & above)
            .then(pl.lit(models.TrendRegime.uptrend.value))
            .when((adx >= TRENDING_ADX) & (minus_di > plus_di) & below)
            .then(pl.lit(models.TrendRegime.downtrend.value))
            .otherwise(pl.lit(models.TrendRegime.range.value))
            .alias("trend_regime"),
            pl.when(pl.col("vol_regime_pctile") < LOW_VOLATILITY_PERCENTILE)
            .then(pl.lit(models.VolatilityRegime.low.value))
            .when(pl.col("vol_regime_pctile") > HIGH_VOLATILITY_PERCENTILE)
            .then(pl.lit(models.VolatilityRegime.high.value))
            .when(pl.col("vol_regime_pctile").is_not_null())
            .then(pl.lit(models.VolatilityRegime.normal.value))
            .alias("vol_regime"),
        )
        .drop("true_range")
    )
