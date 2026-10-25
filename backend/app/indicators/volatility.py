"""Volatility: close-to-close and range-based estimators, ATR and bands."""

import math

import polars as pl
import talib

from app.indicators import arrays

ANNUALIZE = math.sqrt(arrays.TRADING_DAYS)
EWMA_LAMBDA = 0.94  # RiskMetrics daily decay


def volatility(bars: pl.DataFrame) -> pl.DataFrame:
    prices = arrays.Prices.of(bars)
    close, high, low = prices.close, prices.high, prices.low
    bb_upper, bb_mid, bb_lower = talib.BBANDS(close, timeperiod=20, nbdevup=2, nbdevdn=2)
    atr_14 = talib.ATR(high, low, close, timeperiod=14)
    keltner_mid = talib.EMA(close, timeperiod=20)
    keltner_width = 2 * talib.ATR(high, low, close, timeperiod=10)
    log_return = (pl.col("close") / pl.col("close").shift(1)).log()
    high_low = (pl.col("high") / pl.col("low")).log()
    close_open = (pl.col("close") / pl.col("open")).log()
    rogers_satchell = (pl.col("high") / pl.col("close")).log() * (
        pl.col("high") / pl.col("open")
    ).log() + (pl.col("low") / pl.col("close")).log() * (pl.col("low") / pl.col("open")).log()
    overnight = (pl.col("open") / pl.col("close").shift(1)).log()
    window = 20
    # Yang-Zhang weight that minimizes the estimator's variance.
    yang_zhang_weight = 0.34 / (1.34 + (window + 1) / (window - 1))
    return (
        bars.with_columns(
            arrays.column("atr_14", atr_14),
            arrays.column("bb_upper", bb_upper),
            arrays.column("bb_mid", bb_mid),
            arrays.column("bb_lower", bb_lower),
            arrays.column("keltner_mid", keltner_mid),
            arrays.column("keltner_upper", keltner_mid + keltner_width),
            arrays.column("keltner_lower", keltner_mid - keltner_width),
            log_return.alias("log_return"),
        )
        .with_columns(
            annualized(pl.col("log_return").rolling_std(20)).alias("vol_cc_20"),
            annualized(pl.col("log_return").rolling_std(60)).alias("vol_cc_60"),
            annualized((high_low.pow(2).rolling_mean(window) / (4 * math.log(2))).sqrt()).alias(
                "vol_parkinson_20"
            ),
            annualized(
                (0.5 * high_low.pow(2) - (2 * math.log(2) - 1) * close_open.pow(2))
                .rolling_mean(window)
                .clip(lower_bound=0)
                .sqrt()
            ).alias("vol_garman_klass_20"),
            annualized(rogers_satchell.rolling_mean(window).clip(lower_bound=0).sqrt()).alias(
                "vol_rogers_satchell_20"
            ),
            annualized(
                (
                    overnight.rolling_var(window)
                    + yang_zhang_weight * close_open.rolling_var(window)
                    + (1 - yang_zhang_weight) * rogers_satchell.rolling_mean(window)
                )
                .clip(lower_bound=0)
                .sqrt()
            ).alias("vol_yang_zhang_20"),
            annualized(
                pl.col("log_return")
                .pow(2)
                .ewm_mean(alpha=1 - EWMA_LAMBDA, adjust=False, min_samples=20)
                .sqrt()
            ).alias("vol_ewma"),
            (pl.col("atr_14") / pl.col("close")).alias("atr_pct_14"),
            (
                (pl.col("close") - pl.col("bb_lower")) / (pl.col("bb_upper") - pl.col("bb_lower"))
            ).alias("bb_pct_b"),
            ((pl.col("bb_upper") - pl.col("bb_lower")) / pl.col("bb_mid")).alias("bb_bandwidth"),
            pl.col("high").rolling_max(20).alias("donchian_upper_20"),
            pl.col("low").rolling_min(20).alias("donchian_lower_20"),
        )
        .with_columns(
            ((pl.col("donchian_upper_20") + pl.col("donchian_lower_20")) / 2).alias(
                "donchian_mid_20"
            )
        )
    )


def annualized(daily: pl.Expr) -> pl.Expr:
    return daily * ANNUALIZE
