"""Target weights at a decision date: which assets to hold and how much of each.

Every function takes the price history up to the decision date (rows = days, columns =
assets) and never looks past it, so a backtest only uses what was known at the time.
"""

import logging
import math
import warnings

import numpy as np
import numpy.typing as npt
from skfolio import exceptions, optimization

from app.strategies import spec

log = logging.getLogger(__name__)

Floats = npt.NDArray[np.float64]
Mask = npt.NDArray[np.bool_]

TRADING_DAYS = 252
MIN_HISTORY = 20
MIN_VOLATILITY = 1e-8


def daily_returns(closes: Floats, window: int) -> Floats:
    """Simple daily returns over the last ``window`` days (fewer when history is short)."""
    recent = closes[-(window + 1) :]
    return recent[1:] / recent[:-1] - 1


def cap_weights(weights: Floats, cash: float, cap: float) -> tuple[Floats, float]:
    """Clip every weight to ``cap`` and spread the excess over the uncapped ones, in
    proportion; what nobody can take goes to cash."""
    weights = weights.copy()
    for _ in range(len(weights) + 1):
        over = weights > cap + 1e-12
        if not over.any():
            break
        excess = float((weights[over] - cap).sum())
        weights[over] = cap
        room = weights < cap - 1e-12
        if not room.any():
            cash += excess
            break
        base = weights[room]
        share = base / base.sum() if base.sum() > 0 else np.full(len(base), 1 / len(base))
        weights[room] = base + excess * share
    return weights, cash


def momentum_selection(
    closes: Floats, top: int, window: int, skip: int
) -> tuple[Mask, Mask] | None:
    """(the ``top`` assets by past return, those of them whose return is positive), or None
    while the history is shorter than ``window + skip`` days."""
    lookback = window + skip
    if len(closes) <= lookback:
        return None
    past = closes[-1 - skip] / closes[-1 - lookback] - 1
    order = np.argsort(-past, kind="stable")
    selected = np.zeros(len(past), dtype=bool)
    selected[order[:top]] = True
    return selected, selected & (past > 0)


def given_shares(base: Floats, active: Mask) -> Floats:
    shares = np.where(active, base, 0.0)
    total = shares.sum()
    return shares / total if total > 0 else equal_shares(active)


def equal_shares(active: Mask) -> Floats:
    count = int(active.sum())
    return np.where(active, 1 / count, 0.0) if count else np.zeros(len(active))


def inverse_volatility_shares(returns: Floats, active: Mask) -> Floats:
    deviations = np.maximum(returns.std(axis=0, ddof=1), MIN_VOLATILITY)
    inverse = np.where(active, 1 / deviations, 0.0)
    return inverse / inverse.sum()


def hrp_shares(returns: Floats, active: Mask) -> Floats:
    shares = np.zeros(len(active))
    columns = np.flatnonzero(active)
    if len(columns) == 1:
        shares[columns] = 1.0
        return shares
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = optimization.HierarchicalRiskParity().fit(returns[:, columns])
    fitted = np.asarray(model.weights_, dtype=np.float64)
    shares[columns] = fitted / fitted.sum()
    return shares


def allocate(
    weighting: spec.Weighting, base: Floats, active: Mask, closes: Floats, window: int
) -> Floats:
    """Shares of the risky budget (summing to 1 over the active assets)."""
    if not active.any():
        return np.zeros(len(active))
    match weighting:
        case spec.Weighting.given:
            return given_shares(base, active)
        case spec.Weighting.equal:
            return equal_shares(active)
    returns = daily_returns(closes, window)
    if len(returns) < MIN_HISTORY:
        return equal_shares(active)
    if weighting is spec.Weighting.inverse_volatility:
        return inverse_volatility_shares(returns, active)
    if (returns[:, active].std(axis=0, ddof=1) < MIN_VOLATILITY).any():
        return equal_shares(active)
    try:
        return hrp_shares(returns, active)
    except (ValueError, np.linalg.LinAlgError, exceptions.SkfolioError) as error:
        log.info("HRP failed (%s); equal weights for this rebalance", error)
        return equal_shares(active)


def trend_filter(closes: Floats, window: int) -> Mask:
    """Assets closing below their ``window``-day average (False while the window fills)."""
    if len(closes) < window:
        return np.zeros(closes.shape[1], dtype=bool)
    return closes[-1] < closes[-window:].mean(axis=0)


def volatility_scale(closes: Floats, weights: Floats, target: float, window: int) -> float:
    """The fraction of the risky weights to keep so that their estimated annual volatility
    is at most ``target``; 1 while the history is too short."""
    returns = daily_returns(closes, window)
    if len(returns) < MIN_HISTORY or not weights.any():
        return 1.0
    portfolio = returns @ weights
    volatility = float(portfolio.std(ddof=1)) * math.sqrt(TRADING_DAYS)
    return min(1.0, target / volatility) if volatility > MIN_VOLATILITY else 1.0


def target(
    strategy: spec.InvestmentStrategy, closes: Floats, base: Floats, cash: float
) -> tuple[Floats, float]:
    """The target weights (per asset) and cash at the last row of ``closes``.

    Order: momentum selection, weighting, cap, trend filter, volatility target."""
    budget = 1 - cash
    active = np.ones(len(base), dtype=bool)
    if strategy.momentum_top:
        picked = momentum_selection(
            closes, strategy.momentum_top, strategy.momentum_window, strategy.momentum_skip
        )
        if picked is not None:
            selected, positive = picked
            dropped = int(selected.sum() - positive.sum())
            cash += budget * dropped / max(int(selected.sum()), 1)
            budget -= budget * dropped / max(int(selected.sum()), 1)
            active = positive
    shares = allocate(strategy.weighting, base, active, closes, strategy.risk_window)
    if not active.any():
        cash += budget
        budget = 0.0
    weights = shares * budget
    if strategy.position_cap:
        weights, cash = cap_weights(weights, cash, strategy.position_cap)
    if strategy.trend_window:
        below = trend_filter(closes, strategy.trend_window)
        cash += float(weights[below].sum())
        weights = np.where(below, 0.0, weights)
    if strategy.target_volatility:
        scale = volatility_scale(
            closes, weights, strategy.target_volatility, strategy.volatility_window
        )
        cash += float(weights.sum()) * (1 - scale)
        weights = weights * scale
    return weights, cash


def lookback_days(strategy: spec.InvestmentStrategy) -> int:
    """Trading days of history the rules need before the first decision."""
    needs = [strategy.trend_window or 0]
    if strategy.momentum_top:
        needs.append(strategy.momentum_window + strategy.momentum_skip + 1)
    if strategy.weighting in (spec.Weighting.inverse_volatility, spec.Weighting.hrp):
        needs.append(strategy.risk_window + 1)
    if strategy.target_volatility:
        needs.append(strategy.volatility_window + 1)
    return max(needs)
