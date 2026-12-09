"""Incubation: a saved strategy tracked live from the day its rules were saved, judged
against a failure rule set in advance.

A backtest is chosen after looking at the past, so only the days after that choice test
it honestly. Professional system traders paper-trade a system before trusting it and
decide beforehand what result means it has stopped working.
"""

import datetime
from typing import Literal

import pendulum
import pydantic

from app import models
from app.strategies import backtest, replay, spec, stats

MIN_LIVE_DAYS = 5
HISTORY_YEARS = 5

Status = Literal["not_tracked", "waiting", "on_track", "failed"]


class Incubation(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str
    name: str
    status: Status
    reason: str | None = None
    started_on: datetime.date | None = None
    days: int = pydantic.Field(0, description="Trading days with prices since the start")
    live_return: float | None = None
    live_max_drawdown: float | None = None
    benchmark: str | None = None
    benchmark_return: float | None = None
    excess_return: float | None = pydantic.Field(None, description="Live return - benchmark's")
    drawdown_limit: float | None = pydantic.Field(
        None, description="Failure past this fall from a high (a positive fraction)"
    )
    drawdown_limit_source: Literal["yours", "simulated"] | None = None
    lag_limit: float | None = pydantic.Field(
        None, description="Failure this far behind the benchmark"
    )
    breaches: list[str] = pydantic.Field(default_factory=list)
    equity: list[backtest.CurvePoint] = pydantic.Field(default_factory=list)


class Incubator:
    def __init__(self, replayer: replay.Replayer, history_years: int = HISTORY_YEARS) -> None:
        self.replayer = replayer
        self.history_years = history_years

    def evaluate(
        self, strategy: spec.InvestmentStrategy, started_on: pendulum.Date | None
    ) -> Incubation:
        found = Incubation(key=strategy.key, name=strategy.name, status="not_tracked")
        if started_on is None:
            found.reason = (
                "Predefined strategies are not incubated: duplicate one and save it to track "
                "it from that day."
                if strategy.builtin
                else "Save the strategy to start its live track."
            )
            return found
        found.started_on = started_on
        found.status = "waiting"
        found.benchmark = self.replayer.benchmark
        found.lag_limit = strategy.failure_lag
        result, curve = self.replayer.curve(strategy, started_on, min_days=2)
        if curve is None or len(curve.dates) < MIN_LIVE_DAYS:
            days = len(curve.dates) if curve else 0
            found.days = days
            too_short = curve is not None or (result.reason or "").startswith("Only")
            found.reason = (
                f"{days} trading days with prices since {started_on}; the live check starts "
                f"after {MIN_LIVE_DAYS} (prices load weekly)."
                if too_short
                else result.reason
            )
            return found
        found.days = len(curve.dates)
        found.equity = backtest.sample(curve.equity.tolist(), curve.dates)
        found.live_return = float(curve.equity[-1] / curve.equity[0] - 1)
        found.live_max_drawdown = float(stats.drawdown_curve(curve.equity).min())
        reference = self.replayer.benchmark_curve(started_on)
        if reference is not None:
            found.benchmark_return = float(reference.equity[-1] / reference.equity[0] - 1)
            found.excess_return = found.live_return - found.benchmark_return
        if strategy.failure_drawdown:
            found.drawdown_limit = strategy.failure_drawdown
            found.drawdown_limit_source = "yours"
        else:
            found.drawdown_limit = self.simulated_limit(strategy, started_on, found.days)
            found.drawdown_limit_source = "simulated" if found.drawdown_limit else None
        found.breaches = breaches(found)
        found.status = "failed" if found.breaches else "on_track"
        return found

    def simulated_limit(
        self, strategy: spec.InvestmentStrategy, started_on: pendulum.Date, days: int
    ) -> float | None:
        """The fall that only 5% of bootstrap paths as long as the live track exceed, from
        the replay of the years before the start."""
        _, history = self.replayer.curve(strategy, started_on.subtract(years=self.history_years))
        if history is None:
            return None
        before = sum(1 for day in history.dates if day <= started_on)
        return stats.drawdown_limit(stats.returns_of(history.equity[:before]), days)


def breaches(found: Incubation) -> list[str]:
    reasons: list[str] = []
    drawdown, limit = found.live_max_drawdown, found.drawdown_limit
    if drawdown is not None and limit is not None and drawdown <= -limit:
        source = (
            "your limit"
            if found.drawdown_limit_source == "yours"
            else "the 95th percentile of simulated drawdowns"
        )
        reasons.append(f"Fell {-drawdown:.1%} from a high, past {source} ({limit:.1%}).")
    excess, lag = found.excess_return, found.lag_limit
    if excess is not None and lag is not None and excess <= -lag:
        reasons.append(f"Trails {found.benchmark} by {-excess:.1%}, past your limit ({lag:.1%}).")
    return reasons
