"""Robustness sweep: replay a strategy with one rule set to each value of a grid.

A rule that only works at its chosen value (200 days but not 175 or 225) is probably
fitted to noise. Each grid point is another variant tried, so it also counts towards the
deflated Sharpe ratio.
"""

import math
from collections.abc import Sequence
from typing import Literal

import pydantic

from app import models
from app.strategies import replay, spec

Parameter = Literal[
    "trend_window",
    "band",
    "position_cap",
    "momentum_top",
    "momentum_window",
    "target_volatility",
    "volatility_window",
    "risk_window",
]

GRIDS: dict[str, tuple[float, ...]] = {
    "trend_window": (100, 125, 150, 175, 200, 225, 250, 275, 300),
    "band": (0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.10),
    "position_cap": (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50),
    "momentum_top": (1, 2, 3, 4, 5),
    "momentum_window": (63, 126, 189, 252, 315),
    "target_volatility": (0.06, 0.08, 0.10, 0.12, 0.14, 0.16, 0.20),
    "volatility_window": (21, 42, 63, 126, 252),
    "risk_window": (63, 126, 252, 378, 504),
}
INTEGER = frozenset(
    {"trend_window", "momentum_top", "momentum_window", "volatility_window", "risk_window"}
)


class SweepRequest(pydantic.BaseModel):
    strategy: spec.InvestmentStrategy
    parameter: Parameter


class SweepPoint(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    value: float
    chosen: bool
    status: Literal["ok", "no_result"]
    reason: str | None = None
    annual_return: float | None = None
    volatility: float | None = None
    max_drawdown: float | None = None
    sharpe: float | None = None


class SweepResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    parameter: Parameter
    years: int
    points: list[SweepPoint]
    fragile: bool | None = pydantic.Field(
        description="A neighbouring value's Sharpe ratio is lower by more than half its "
        "standard error; null when it can't be judged"
    )
    verdict: str


def parameters(strategy: spec.InvestmentStrategy) -> list[Parameter]:
    """The parameters the strategy actually uses."""
    found: list[Parameter] = []
    if strategy.trend_window:
        found.append("trend_window")
    if strategy.rebalance is spec.Rebalance.band:
        found.append("band")
    if strategy.position_cap:
        found.append("position_cap")
    if strategy.momentum_top:
        found.extend(("momentum_top", "momentum_window"))
    if strategy.target_volatility:
        found.extend(("target_volatility", "volatility_window"))
    if strategy.weighting in (spec.Weighting.inverse_volatility, spec.Weighting.hrp):
        found.append("risk_window")
    return found


def current(strategy: spec.InvestmentStrategy, parameter: Parameter) -> float:
    value = getattr(strategy, parameter)
    return float(value) if value is not None else math.nan


def grid_variants(
    strategy: spec.InvestmentStrategy, parameter: Parameter
) -> list[tuple[float, spec.InvestmentStrategy]]:
    chosen = current(strategy, parameter)
    values = sorted({*GRIDS[parameter], chosen})
    found: list[tuple[float, spec.InvestmentStrategy]] = []
    for value in values:
        typed: float | int = round(value) if parameter in INTEGER else value
        found.append((value, strategy.model_copy(update={parameter: typed})))
    return found


def judge(points: Sequence[SweepPoint], years: int) -> tuple[bool | None, str]:
    index = next((i for i, point in enumerate(points) if point.chosen), None)
    if index is None or points[index].sharpe is None:
        return None, "The chosen value has no result to compare."
    chosen = points[index]
    sharpe = chosen.sharpe or 0.0
    neighbours = [
        point.sharpe
        for point in (points[i] for i in (index - 1, index + 1) if 0 <= i < len(points))
        if point.sharpe is not None
    ]
    if not neighbours:
        return None, "No neighbouring value has a result to compare."
    error = math.sqrt((1 + sharpe**2 / 2) / max(years, 1))
    drop = sharpe - min(neighbours)
    if drop > error / 2:
        return True, (
            f"Fragile: a neighbouring value's Sharpe ratio is {drop:.2f} lower, more than half "
            f"the noise in a {years}-year Sharpe ratio ({error:.2f}). The chosen value may be "
            "fitted to the past."
        )
    return False, (
        "Robust: the neighbouring values give similar results, so the rule doesn't hinge on "
        "the exact number."
    )


def replay_grid(
    replayer: replay.Replayer,
    strategy: spec.InvestmentStrategy,
    parameter: Parameter,
    years: int,
) -> SweepResult:
    chosen = current(strategy, parameter)
    points: list[SweepPoint] = []
    for value, variant in grid_variants(strategy, parameter):
        result = replayer.run(variant, years)
        metrics = result.metrics
        points.append(
            SweepPoint(
                value=value,
                chosen=value == chosen,
                status=result.status,
                reason=result.reason,
                annual_return=metrics.annual_return if metrics else None,
                volatility=metrics.volatility if metrics else None,
                max_drawdown=metrics.max_drawdown if metrics else None,
                sharpe=metrics.sharpe if metrics else None,
            )
        )
    fragile, verdict = judge(points, years)
    return SweepResult(
        parameter=parameter, years=years, points=points, fragile=fragile, verdict=verdict
    )
