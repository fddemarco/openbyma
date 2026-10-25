"""Target methods: how far the price may go in a few bars, from the indicators.

Every method returns a band around an expected price. Buy targets are the lower
bound and sell targets the upper bound of a two-sided interval at the requested
confidence, assuming log-normal moves whose spread grows with the square root
of the horizon.
"""

import math
from typing import Protocol

from app import indicators
from app.indicators import arrays
from app.targets import models

# Most responsive first: the next-bar GARCH forecast, then the smoothed and windowed estimators.
VOLATILITY_SOURCES = (
    "garch_vol_forecast",
    "garch_vol",
    "vol_ewma",
    "vol_yang_zhang_20",
    "vol_cc_20",
)


class TargetMethod(Protocol):
    def band(
        self, bar: indicators.IndicatorBar, horizon: int, z_score: float
    ) -> models.Band | None: ...


def daily_volatility(bar: indicators.IndicatorBar) -> tuple[float, str] | None:
    """The first known annualized volatility of ``VOLATILITY_SOURCES``, as a daily sigma."""
    for column in VOLATILITY_SOURCES:
        value = getattr(bar, column)
        if isinstance(value, float) and value > 0:
            return value / math.sqrt(arrays.TRADING_DAYS), column
    return None


def log_band(close: float, drift: float, spread: float) -> models.Band:
    return models.Band(
        expected=close * math.exp(drift),
        low=close * math.exp(drift - spread),
        high=close * math.exp(drift + spread),
    )


class VolatilityBand:
    """No view on direction: the expected price is today's close."""

    def band(
        self, bar: indicators.IndicatorBar, horizon: int, z_score: float
    ) -> models.Band | None:
        volatility = daily_volatility(bar)
        if volatility is None:
            return None
        sigma, _ = volatility
        return log_band(bar.close, 0.0, z_score * sigma * math.sqrt(horizon))


class TrendBand:
    """Extends the 20-bar regression trend, shrunk by how well the line fits (R²)."""

    def band(
        self, bar: indicators.IndicatorBar, horizon: int, z_score: float
    ) -> models.Band | None:
        volatility = daily_volatility(bar)
        if volatility is None or bar.linreg_slope_20 is None:
            return None
        sigma, _ = volatility
        drift = bar.linreg_slope_20 / arrays.TRADING_DAYS * (bar.linreg_r2_20 or 0.0) * horizon
        return log_band(bar.close, drift, z_score * sigma * math.sqrt(horizon))


class AtrBand:
    """Keltner-style: the close plus or minus a multiple of the 14-bar ATR."""

    def band(
        self, bar: indicators.IndicatorBar, horizon: int, z_score: float
    ) -> models.Band | None:
        if bar.atr_14 is None:
            return None
        width = z_score * bar.atr_14 * math.sqrt(horizon)
        return models.Band(
            expected=bar.close, low=max(bar.close - width, 0.0), high=bar.close + width
        )


METHODS: dict[models.Method, TargetMethod] = {
    models.Method.volatility: VolatilityBand(),
    models.Method.trend: TrendBand(),
    models.Method.atr: AtrBand(),
}
