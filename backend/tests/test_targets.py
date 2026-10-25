import datetime
import math

import pytest

from app import indicators, targets


def bar(day: int = 1, close: float = 100.0, **values: float | None) -> indicators.IndicatorBar:
    prices = {"open": close, "high": close, "low": close, "close": close}
    return indicators.IndicatorBar.model_validate(
        {
            "symbol": "GGAL",
            "settlement": "24HS",
            "trade_date": datetime.date(2026, 10, day),
            "volume": 1000,
            "turnover": close * 1000,
            **prices,
            **values,
        }
    )


def test_z_score_is_the_two_sided_quantile() -> None:
    assert targets.z_score(0.8) == pytest.approx(1.2816, abs=1e-4)
    assert targets.z_score(0.95) == pytest.approx(1.96, abs=1e-3)


def test_weekdays_skip_the_weekend() -> None:
    friday = datetime.date(2026, 10, 23)
    assert targets.weekdays_after(friday, 1) == datetime.date(2026, 10, 26)
    assert targets.weekdays_after(friday, 6) == datetime.date(2026, 11, 2)


def test_volatility_band_widens_with_the_square_root_of_the_horizon() -> None:
    annual = 0.32
    analysed = bar(vol_ewma=annual)
    result = targets.plan(analysed, [], targets.Method.volatility, 0.8, [16, 4, 4])

    assert [target.horizon for target in result.targets] == [4, 16]
    assert result.volatility_source == "vol_ewma"
    sigma = annual / math.sqrt(252)
    four, sixteen = result.targets
    assert four.sell == pytest.approx(100 * math.exp(targets.z_score(0.8) * sigma * 2))
    assert four.buy * four.sell == pytest.approx(100**2)
    assert four.expected == 100
    assert math.log(sixteen.sell / 100) == pytest.approx(2 * math.log(four.sell / 100))
    assert four.buy_pct < 0 < four.sell_pct


def test_garch_forecast_is_preferred() -> None:
    analysed = bar(garch_vol_forecast=0.5, vol_ewma=0.2)
    assert targets.daily_volatility(analysed) == (
        pytest.approx(0.5 / math.sqrt(252)),
        "garch_vol_forecast",
    )


def test_trend_band_follows_the_regression_slope() -> None:
    analysed = bar(vol_ewma=0.3, linreg_slope_20=0.504, linreg_r2_20=0.5)
    [target] = targets.plan(analysed, [], targets.Method.trend, 0.8, [10]).targets
    # 0.504 / 252 per bar, shrunk by R² 0.5, over 10 bars.
    assert target.expected == pytest.approx(100 * math.exp(0.01))


def test_atr_band() -> None:
    [target] = targets.plan(bar(atr_14=2.0), [], targets.Method.atr, 0.8, [4]).targets
    width = targets.z_score(0.8) * 2.0 * 2
    assert (target.buy, target.sell) == (pytest.approx(100 - width), pytest.approx(100 + width))


def test_missing_inputs_give_no_targets() -> None:
    assert targets.plan(bar(), [], targets.Method.volatility, 0.8, [2]).targets == []


def test_past_analysis_dates_report_the_realized_close() -> None:
    analysed = bar(vol_ewma=0.3)
    later = [bar(day=2, close=101), bar(day=5, close=150)]
    first, second, third = targets.plan(
        analysed, later, targets.Method.volatility, 0.8, [1, 2, 3]
    ).targets
    assert (first.realized_close, first.within) == (101, True)
    assert (second.realized_date, second.within) == (datetime.date(2026, 10, 5), False)
    assert third.realized_close is None and third.within is None
