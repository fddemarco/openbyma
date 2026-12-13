import math

import numpy as np
import pytest

from app import portfolio
from app.portfolio import risk


def test_volatility_limit_is_converted_to_daily_units() -> None:
    limits = risk.limits(portfolio.RiskCap(measure=portfolio.RiskMeasure.volatility, limit=0.3))
    assert limits.max_standard_deviation == pytest.approx(0.3 / math.sqrt(252))
    assert limits.max_cvar is None
    assert limits.max_cdar is None


def test_tail_and_drawdown_limits_pass_through() -> None:
    cvar = risk.limits(portfolio.RiskCap(measure=portfolio.RiskMeasure.cvar, limit=0.04))
    cdar = risk.limits(portfolio.RiskCap(measure=portfolio.RiskMeasure.cdar, limit=0.2))
    assert (cvar.max_cvar, cvar.max_standard_deviation) == (0.04, None)
    assert (cdar.max_cdar, cdar.max_cvar) == (0.2, None)


def test_score_measures_each_risk() -> None:
    returns = np.array([0.01, -0.02] * 50)
    assert risk.score(returns, portfolio.RiskMeasure.volatility) == pytest.approx(
        np.std(returns, ddof=1) * math.sqrt(252)
    )
    # Half the days lose 2 %, so the worst 5 % average a 2 % loss.
    assert risk.score(returns, portfolio.RiskMeasure.cvar) == pytest.approx(0.02)
    # Cumulative returns lose 1 % every two days, so the deepest drawdowns near 50 %.
    assert risk.score(returns, portfolio.RiskMeasure.cdar) == pytest.approx(0.5, abs=0.05)


def test_presets_rise_from_conservative_to_aggressive() -> None:
    for info in portfolio.risk_measures():
        limits = [preset.limit for preset in info.presets]
        assert limits == sorted(limits)
        assert len(set(limits)) == 3
