"""Robustness sweeps: replay a strategy with one rule set to each value of a grid, two
rules over a small grid of both, or the same rules from each start year.

A rule that only works at its chosen value (200 days but not 175 or 225) is probably
fitted to noise, and so is a pair of rules that only works in one corner of their grid.
Each grid point is another variant tried, so it also counts towards the deflated Sharpe
ratio. The start-year sweep changes no rule: it shows how much the result depends on when
the replay begins.
"""

import math
from collections.abc import Sequence
from typing import Literal

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt

from app import market, models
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
GRID_SIDE = 5
# A replay that starts later than this after the first of January has no prices for
# that start: it would repeat a later year under an earlier label.
START_GRACE_DAYS = 10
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


class GridRequest(pydantic.BaseModel):
    strategy: spec.InvestmentStrategy
    rows: Parameter
    columns: Parameter


class GridCell(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    row_value: float
    column_value: float
    chosen: bool
    status: Literal["ok", "no_result"]
    reason: str | None = None
    annual_return: float | None = None
    max_drawdown: float | None = None
    sharpe: float | None = None


class GridResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    rows: Parameter
    columns: Parameter
    years: int
    row_values: list[float]
    column_values: list[float]
    cells: list[GridCell] = pydantic.Field(description="Row by row")
    fragile: bool | None = pydantic.Field(
        description="A neighbouring cell's Sharpe ratio is lower by more than half its "
        "standard error; null when it can't be judged"
    )
    verdict: str


class StartRequest(pydantic.BaseModel):
    strategy: spec.InvestmentStrategy


class StartPoint(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    start: pendulum_dt.Date
    status: Literal["ok", "no_result"]
    reason: str | None = None
    annual_return: float | None = None
    max_drawdown: float | None = None
    sharpe: float | None = None


class StartResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    years: int
    points: list[StartPoint] = pydantic.Field(description="Oldest start first")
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


def typed(parameter: Parameter, value: float) -> float | int:
    return round(value) if parameter in INTEGER else value


def grid_variants(
    strategy: spec.InvestmentStrategy, parameter: Parameter
) -> list[tuple[float, spec.InvestmentStrategy]]:
    chosen = current(strategy, parameter)
    values = sorted({*GRIDS[parameter], chosen})
    return [
        (value, strategy.model_copy(update={parameter: typed(parameter, value)}))
        for value in values
    ]


def around(parameter: Parameter, chosen: float, side: int = GRID_SIDE) -> list[float]:
    """``side`` grid values centred on the chosen one (shifted at the ends of the grid)."""
    values = sorted({*GRIDS[parameter], chosen})
    index = values.index(chosen)
    start = max(0, min(index - side // 2, len(values) - side))
    return values[start : start + side]


def grid_2d_variants(
    strategy: spec.InvestmentStrategy, rows: Parameter, columns: Parameter
) -> list[tuple[float, float, spec.InvestmentStrategy]]:
    return [
        (
            row,
            column,
            strategy.model_copy(update={rows: typed(rows, row), columns: typed(columns, column)}),
        )
        for row in around(rows, current(strategy, rows))
        for column in around(columns, current(strategy, columns))
    ]


def verdict_of(
    sharpe: float, neighbours: Sequence[float], years: int, what: str, rule: str
) -> tuple[bool, str]:
    error = math.sqrt((1 + sharpe**2 / 2) / max(years, 1))
    drop = sharpe - min(neighbours)
    if drop > error / 2:
        return True, (
            f"Fragile: a neighbouring {what}'s Sharpe ratio is {drop:.2f} lower, more than "
            f"half the noise in a {years}-year Sharpe ratio ({error:.2f}). The chosen {rule} "
            "may be fitted to the past."
        )
    return False, (
        f"Robust: the neighbouring {what}s give similar results, so the {rule} doesn't hinge "
        "on exact numbers."
    )


def judge(points: Sequence[SweepPoint], years: int) -> tuple[bool | None, str]:
    index = next((i for i, point in enumerate(points) if point.chosen), None)
    if index is None or points[index].sharpe is None:
        return None, "The chosen value has no result to compare."
    neighbours = [
        point.sharpe
        for point in (points[i] for i in (index - 1, index + 1) if 0 <= i < len(points))
        if point.sharpe is not None
    ]
    if not neighbours:
        return None, "No neighbouring value has a result to compare."
    return verdict_of(points[index].sharpe or 0.0, neighbours, years, "value", "value")


def judge_grid(
    cells: Sequence[GridCell],
    row_values: Sequence[float],
    column_values: Sequence[float],
    years: int,
) -> tuple[bool | None, str]:
    """The chosen cell against the up to 8 cells around it."""
    chosen = next((cell for cell in cells if cell.chosen), None)
    if chosen is None or chosen.sharpe is None:
        return None, "The chosen pair of values has no result to compare."
    row = row_values.index(chosen.row_value)
    column = column_values.index(chosen.column_value)
    neighbours = [
        cell.sharpe
        for cell in cells
        if cell.sharpe is not None
        and not cell.chosen
        and abs(row_values.index(cell.row_value) - row) <= 1
        and abs(column_values.index(cell.column_value) - column) <= 1
    ]
    if not neighbours:
        return None, "No neighbouring cell has a result to compare."
    return verdict_of(chosen.sharpe, neighbours, years, "cell", "pair of values")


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


def replay_grid_2d(
    replayer: replay.Replayer,
    strategy: spec.InvestmentStrategy,
    rows: Parameter,
    columns: Parameter,
    years: int,
) -> GridResult:
    chosen = (current(strategy, rows), current(strategy, columns))
    cells: list[GridCell] = []
    for row, column, variant in grid_2d_variants(strategy, rows, columns):
        result = replayer.run(variant, years)
        metrics = result.metrics
        cells.append(
            GridCell(
                row_value=row,
                column_value=column,
                chosen=(row, column) == chosen,
                status=result.status,
                reason=result.reason,
                annual_return=metrics.annual_return if metrics else None,
                max_drawdown=metrics.max_drawdown if metrics else None,
                sharpe=metrics.sharpe if metrics else None,
            )
        )
    row_values = around(rows, chosen[0])
    column_values = around(columns, chosen[1])
    fragile, verdict = judge_grid(cells, row_values, column_values, years)
    return GridResult(
        rows=rows,
        columns=columns,
        years=years,
        row_values=row_values,
        column_values=column_values,
        cells=cells,
        fragile=fragile,
        verdict=verdict,
    )


def start_dates(today: pendulum.Date, years: int) -> list[pendulum.Date]:
    """The first of January of each of the last ``years`` years, this one included, oldest first."""
    return [pendulum.date(today.year - back, 1, 1) for back in range(years - 1, -1, -1)]


def describe_starts(points: Sequence[StartPoint]) -> str:
    done = [point for point in points if point.annual_return is not None]
    if len(done) < 2:
        return "Too few start years with a result to compare."
    worst = min(done, key=lambda point: point.annual_return or 0.0)
    best = max(done, key=lambda point: point.annual_return or 0.0)
    deepest = min(done, key=lambda point: point.max_drawdown or 0.0)
    return (
        f"Starting in {worst.start.year} gives {worst.annual_return:.1%} a year, starting in "
        f"{best.start.year} {best.annual_return:.1%}; the deepest fall, "
        f"{-(deepest.max_drawdown or 0.0):.1%}, starts in {deepest.start.year}. A result that "
        "swings a lot with the start year owes much to timing."
    )


def replay_start_years(
    replayer: replay.Replayer, strategy: spec.InvestmentStrategy, years: int
) -> StartResult:
    points: list[StartPoint] = []
    for start in start_dates(replayer.backtester.today, years):
        result = replayer.run_since(strategy, start)
        metrics = result.metrics
        late = result.start is not None and market.as_date(result.start) > start.add(
            days=START_GRACE_DAYS
        )
        if late:
            metrics = None
        points.append(
            StartPoint(
                start=start,
                status="no_result" if late else result.status,
                reason=f"Prices start on {result.start}" if late else result.reason,
                annual_return=metrics.annual_return if metrics else None,
                max_drawdown=metrics.max_drawdown if metrics else None,
                sharpe=metrics.sharpe if metrics else None,
            )
        )
    return StartResult(years=years, points=points, verdict=describe_starts(points))
