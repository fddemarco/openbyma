"""Momentum and strength oscillators."""

import polars as pl
import talib

from app.indicators import arrays


def momentum(bars: pl.DataFrame) -> pl.DataFrame:
    prices = arrays.Prices.of(bars)
    close, high, low = prices.close, prices.high, prices.low
    stoch_k, stoch_d = talib.STOCH(
        high, low, close, fastk_period=14, slowk_period=3, slowd_period=3
    )
    # TA-Lib's fast %D over the raw stochastic of RSI is the usual smoothed StochRSI.
    _, stoch_rsi = talib.STOCHRSI(close, timeperiod=14, fastk_period=14, fastd_period=3)
    change = pl.col("close").diff()
    return bars.with_columns(
        arrays.column("rsi_14", talib.RSI(close, timeperiod=14)),
        arrays.column("rsi_2", talib.RSI(close, timeperiod=2)),
        arrays.column("stoch_k", stoch_k),
        arrays.column("stoch_d", stoch_d),
        arrays.column("stoch_rsi_14", stoch_rsi),
        arrays.column("williams_r_14", talib.WILLR(high, low, close, timeperiod=14)),
        arrays.column("cci_20", talib.CCI(high, low, close, timeperiod=20)),
        arrays.column("roc_10", talib.ROC(close, timeperiod=10)),
        arrays.column(
            "ppo", talib.PPO(close, fastperiod=12, slowperiod=26, matype=talib.MA_Type.EMA)
        ),
        arrays.column("trix_15", talib.TRIX(close, timeperiod=15)),
        arrays.column(
            "ultimate_osc",
            talib.ULTOSC(high, low, close, timeperiod1=7, timeperiod2=14, timeperiod3=28),
        ),
    ).with_columns(
        (100 * double_smoothed(change) / double_smoothed(change.abs())).alias("tsi"),
        # 12-1 momentum (Jegadeesh-Titman): the last year's return, skipping the latest month.
        (pl.col("close").shift(21) / pl.col("close").shift(252) - 1).alias("momentum_12_1"),
    )


def double_smoothed(values: pl.Expr) -> pl.Expr:
    """EMA(13) of EMA(25), the True Strength Index smoothing."""
    first = values.ewm_mean(span=25, adjust=False, min_samples=25)
    return first.ewm_mean(span=13, adjust=False, min_samples=13)
