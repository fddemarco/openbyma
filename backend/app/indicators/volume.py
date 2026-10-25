"""Conviction: volume flow, money flow and liquidity."""

import polars as pl
import talib

from app.indicators import arrays

# TradingView's Ease of Movement divisor: keeps the values in a readable range.
EOM_VOLUME_SCALE = 10_000
# Amihud illiquidity is quoted per million of turnover.
AMIHUD_SCALE = 1_000_000


def volume(bars: pl.DataFrame) -> pl.DataFrame:
    prices = arrays.Prices.of(bars)
    close, high, low, traded = prices.close, prices.high, prices.low, prices.volume
    span = pl.col("high") - pl.col("low")
    money_flow_multiplier = (
        pl.when(span > 0)
        .then(((pl.col("close") - pl.col("low")) - (pl.col("high") - pl.col("close"))) / span)
        .otherwise(0.0)
    )
    previous_volume = pl.col("volume").shift(1)
    typical = (pl.col("high") + pl.col("low") + pl.col("close")) / 3
    midpoint = (pl.col("high") + pl.col("low")) / 2
    box_ratio = (pl.col("volume") / EOM_VOLUME_SCALE) / span
    return bars.with_columns(
        arrays.column("obv", talib.OBV(close, traded)),
        arrays.column("ad_line", talib.AD(high, low, close, traded)),
        arrays.column("mfi_14", talib.MFI(high, low, close, traded, timeperiod=14)),
        (
            (money_flow_multiplier * pl.col("volume")).rolling_sum(20)
            / pl.col("volume").rolling_sum(20)
        ).alias("cmf_20"),
        # Against the previous 20 bars, so a spike does not dilute its own baseline.
        (pl.col("volume") / previous_volume.rolling_mean(20)).alias("rel_volume_20"),
        (
            (pl.col("volume") - previous_volume.rolling_mean(20)) / previous_volume.rolling_std(20)
        ).alias("volume_z_20"),
        pl.col("turnover").rolling_mean(20).alias("avg_turnover_20"),
        ((typical * pl.col("volume")).rolling_sum(20) / pl.col("volume").rolling_sum(20)).alias(
            "vwap_20"
        ),
        (pl.col("close").diff() * pl.col("volume"))
        .ewm_mean(span=13, adjust=False, min_samples=13)
        .alias("force_index_13"),
        pl.when(span > 0).then(midpoint.diff() / box_ratio).rolling_mean(14).alias("eom_14"),
        (AMIHUD_SCALE * pl.col("daily_return").abs() / pl.col("turnover"))
        .rolling_mean(20)
        .alias("amihud_20"),
    )
