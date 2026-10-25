"""Direction and trend strength: moving averages, MACD, ADX, Aroon, SAR, SuperTrend, Ichimoku."""

import math

import numpy as np
import polars as pl
import talib

from app.indicators import arrays


def trend(bars: pl.DataFrame) -> pl.DataFrame:
    prices = arrays.Prices.of(bars)
    close, high, low = prices.close, prices.high, prices.low
    macd, macd_signal, macd_hist = talib.MACD(close, fastperiod=12, slowperiod=26, signalperiod=9)
    aroon_down, aroon_up = talib.AROON(high, low, timeperiod=25)
    log_close = np.log(close)
    bar_index = np.arange(len(close), dtype=np.float64)
    supertrend_line, supertrend_direction = supertrend(prices, period=10, multiplier=3.0)
    return bars.with_columns(
        arrays.column("sma_20", talib.SMA(close, timeperiod=20)),
        arrays.column("sma_50", talib.SMA(close, timeperiod=50)),
        arrays.column("sma_200", talib.SMA(close, timeperiod=200)),
        arrays.column("ema_12", talib.EMA(close, timeperiod=12)),
        arrays.column("ema_26", talib.EMA(close, timeperiod=26)),
        arrays.column("ema_50", talib.EMA(close, timeperiod=50)),
        arrays.column("macd", macd),
        arrays.column("macd_signal", macd_signal),
        arrays.column("macd_hist", macd_hist),
        arrays.column("adx_14", talib.ADX(high, low, close, timeperiod=14)),
        arrays.column("plus_di_14", talib.PLUS_DI(high, low, close, timeperiod=14)),
        arrays.column("minus_di_14", talib.MINUS_DI(high, low, close, timeperiod=14)),
        arrays.column("aroon_up_25", aroon_up),
        arrays.column("aroon_down_25", aroon_down),
        arrays.column("aroon_osc_25", talib.AROONOSC(high, low, timeperiod=25)),
        arrays.column("psar", talib.SAR(high, low, acceleration=0.02, maximum=0.2)),
        arrays.column("supertrend", supertrend_line),
        arrays.column("supertrend_dir", supertrend_direction),
        arrays.column("kama_10", talib.KAMA(close, timeperiod=10)),
        # Slope of log price per bar, annualized: the trend's growth rate.
        arrays.column(
            "linreg_slope_20", talib.LINEARREG_SLOPE(log_close, timeperiod=20) * arrays.TRADING_DAYS
        ),
        arrays.column("linreg_r2_20", talib.CORREL(bar_index, log_close, timeperiod=20) ** 2),
    ).with_columns(
        midpoint(9).alias("tenkan"),
        midpoint(26).alias("kijun"),
        ((midpoint(9) + midpoint(26)) / 2).alias("senkou_a"),
        midpoint(52).alias("senkou_b"),
        (pl.col("close") / pl.col("sma_200") - 1).alias("dist_sma_200"),
    )


def midpoint(window: int) -> pl.Expr:
    """Middle of the high-low range over ``window`` bars (the Ichimoku lines)."""
    return (pl.col("high").rolling_max(window) + pl.col("low").rolling_min(window)) / 2


def supertrend(
    prices: arrays.Prices, period: int, multiplier: float
) -> tuple[arrays.FloatArray, arrays.FloatArray]:
    """SuperTrend line and direction (+1 up, -1 down).

    ATR bands around the bar midpoint that only ratchet in the trend's direction;
    the trend flips when the close crosses the opposite band.
    """
    atr = talib.ATR(prices.high, prices.low, prices.close, timeperiod=period)
    midpoints = (prices.high + prices.low) / 2
    upper_basic = midpoints + multiplier * atr
    lower_basic = midpoints - multiplier * atr
    count = len(prices.close)
    upper = np.full(count, np.nan)
    lower = np.full(count, np.nan)
    line = np.full(count, np.nan)
    direction = np.full(count, np.nan)
    close = prices.close
    for i in range(count):
        if math.isnan(atr[i]):
            continue
        if i == 0 or math.isnan(upper[i - 1]):
            upper[i], lower[i], direction[i] = upper_basic[i], lower_basic[i], 1.0
        else:
            ratchets_down = upper_basic[i] < upper[i - 1] or close[i - 1] > upper[i - 1]
            upper[i] = upper_basic[i] if ratchets_down else upper[i - 1]
            ratchets_up = lower_basic[i] > lower[i - 1] or close[i - 1] < lower[i - 1]
            lower[i] = lower_basic[i] if ratchets_up else lower[i - 1]
            if direction[i - 1] > 0:
                direction[i] = -1.0 if close[i] < lower[i] else 1.0
            else:
                direction[i] = 1.0 if close[i] > upper[i] else -1.0
        line[i] = lower[i] if direction[i] > 0 else upper[i]
    return line, direction
