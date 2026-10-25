"""Builds the target set of one ticker on one analysis date."""

import datetime
import statistics
from collections.abc import Sequence

import pendulum

from app import indicators, market
from app.targets import methods, models


def z_score(confidence: float) -> float:
    """Two-sided normal quantile: 0.8 -> 1.28 (10 % of outcomes below the band, 10 % above)."""
    return statistics.NormalDist().inv_cdf((1 + confidence) / 2)


def weekdays_after(day: datetime.date, count: int) -> datetime.date:
    current = pendulum.Date(day.year, day.month, day.day)
    remaining = count
    while remaining:
        current = current.add(days=1)
        if not market.is_weekend(current):
            remaining -= 1
    return datetime.date(current.year, current.month, current.day)


def plan(
    bar: indicators.IndicatorBar,
    later: Sequence[indicators.IndicatorBar],
    method: models.Method,
    confidence: float,
    horizons: Sequence[int],
) -> models.TargetSet:
    """Targets from ``bar`` (the analysis date); ``later`` are the traded bars after it, if any."""
    target_method = methods.METHODS[method]
    z_value = z_score(confidence)
    volatility = methods.daily_volatility(bar)
    targets: list[models.Target] = []
    for horizon in sorted(set(horizons)):
        band = target_method.band(bar, horizon, z_value)
        if band is None:
            continue
        realized = later[horizon - 1] if len(later) >= horizon else None
        targets.append(
            models.Target(
                horizon=horizon,
                target_date=weekdays_after(bar.trade_date, horizon),
                expected=band.expected,
                buy=band.low,
                sell=band.high,
                buy_pct=band.low / bar.close - 1,
                sell_pct=band.high / bar.close - 1,
                realized_close=realized.close if realized else None,
                realized_date=realized.trade_date if realized else None,
                within=band.low <= realized.close <= band.high if realized else None,
            )
        )
    return models.TargetSet(
        symbol=bar.symbol,
        settlement=bar.settlement,
        as_of=bar.trade_date,
        close=bar.close,
        method=method,
        confidence=confidence,
        daily_volatility=volatility[0] if volatility else None,
        volatility_source=volatility[1] if volatility else None,
        targets=targets,
    )
