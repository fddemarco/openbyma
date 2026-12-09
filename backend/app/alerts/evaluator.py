"""Check alert rules against My instruments. An alert fires when its condition starts to
hold (it held at no earlier check), so a lasting condition is reported once, not weekly."""

from collections.abc import Callable, Sequence

import pydantic
from pydantic_extra_types import pendulum_dt

from app import instruments, models, strategies
from app.alerts import catalog

Condition = models.AlertCondition
StrategyCheck = Callable[[str], strategies.Incubation | None]


class Reading(pydantic.BaseModel):
    """A condition's state on one instrument or strategy."""

    holds: bool
    observed: float | None = None
    detail: str = ""


class Fired(pydantic.BaseModel):
    symbol: str
    market_date: pendulum_dt.Date | None = None
    observed: float | None = None
    message: str


def mostly(part: int | None, line: instruments.InstrumentLine) -> Reading | None:
    counts = (line.signals_positive, line.signals_neutral, line.signals_negative)
    if part is None or any(count is None for count in counts):
        return None
    counted = sum(count or 0 for count in counts)
    return Reading(
        holds=counted > 0 and part * 2 > counted,
        observed=part,
        detail=f"{line.signals_positive} positive, {line.signals_neutral} neutral, "
        f"{line.signals_negative} negative",
    )


def percent(value: float) -> str:
    return f"{value * 100:+.1f}%"


def read(rule: models.AlertRuleRead, line: instruments.InstrumentLine) -> Reading | None:
    """None when the data the condition needs is missing."""
    close, value = line.close, rule.value
    if value is None:
        value = catalog.INFO[rule.condition].default
    match rule.condition:
        case Condition.price_above if close is not None and value is not None:
            return Reading(holds=close >= value, observed=close, detail=f"close {close:,.2f}")
        case Condition.price_below if close is not None and value is not None:
            return Reading(holds=close <= value, observed=close, detail=f"close {close:,.2f}")
        case Condition.move_up if line.daily_return is not None and value is not None:
            change = line.daily_return
            return Reading(holds=change >= value, observed=change, detail=f"day {percent(change)}")
        case Condition.move_down if line.daily_return is not None and value is not None:
            change = line.daily_return
            return Reading(holds=change <= -value, observed=change, detail=f"day {percent(change)}")
        case Condition.trend_up | Condition.trend_down if line.trend is not None:
            wanted = "up" if rule.condition is Condition.trend_up else "down"
            return Reading(holds=line.trend == wanted, detail=f"trend {line.trend}")
        case Condition.strong_trend if line.from_high is not None and value is not None:
            return Reading(
                holds=bool(line.above_long_average and line.long_average_rising)
                and line.from_high >= -value,
                observed=line.from_high,
                detail=f"{percent(line.from_high)} from the 250-day high",
            )
        case Condition.below_cost | Condition.above_cost if (
            line.unrealized_return is not None and value is not None
        ):
            change = line.unrealized_return
            holds = change <= -value if rule.condition is Condition.below_cost else change >= value
            return Reading(holds=holds, observed=change, detail=f"{percent(change)} vs your cost")
        case Condition.target_hit if close is not None and line.target_price and line.quantity:
            return Reading(
                holds=close >= line.target_price,
                observed=close,
                detail=f"close {close:,.2f}, target {line.target_price:,.2f}",
            )
        case Condition.signals_negative if line.signals_negative is not None and value is not None:
            return Reading(
                holds=line.signals_negative >= value,
                observed=line.signals_negative,
                detail=f"{line.signals_negative} negative indicators",
            )
        case Condition.signals_mostly_positive:
            return mostly(line.signals_positive, line)
        case Condition.signals_mostly_negative:
            return mostly(line.signals_negative, line)
    return None


def read_strategy(incubation: strategies.Incubation | None) -> Reading | None:
    if incubation is None or incubation.status in ("not_tracked", "waiting"):
        return None
    return Reading(
        holds=incubation.status == "failed",
        observed=incubation.live_return,
        detail=" ".join(incubation.breaches) or "on track",
    )


class AlertEvaluator:
    def __init__(
        self,
        tracker: instruments.InstrumentTracker,
        strategy_check: StrategyCheck | None = None,
    ) -> None:
        self.tracker = tracker
        self.strategy_check = strategy_check
        self.cache: dict[str, instruments.InstrumentLine] | None = None

    def tracked(self) -> dict[str, instruments.InstrumentLine]:
        if self.cache is None:
            self.cache = {line.symbol: line for line in self.tracker.lines()}
        return self.cache

    def targets(self, rule: models.AlertRuleRead) -> list[instruments.InstrumentLine]:
        if rule.symbol is None:
            return list(self.tracked().values())
        found = self.tracked().get(rule.symbol)
        if found is not None:
            return [found]
        item = instruments.Tracked(symbol=rule.symbol, market=rule.market)
        line = self.tracker.line(item, tracked=False)
        self.tracked()[rule.symbol] = line
        return [line]

    def readings(self, rule: models.AlertRuleRead) -> dict[str, tuple[Reading, Fired]]:
        """Each symbol where the condition holds now, with the event it would fire."""
        name = rule.name or catalog.default_name(
            rule.condition, rule.value, rule.symbol, rule.strategy_key
        )
        holding: dict[str, tuple[Reading, Fired]] = {}
        if rule.condition is Condition.strategy_failed:
            if rule.strategy_key and self.strategy_check is not None:
                reading = read_strategy(self.strategy_check(rule.strategy_key))
                if reading is not None and reading.holds:
                    holding[rule.strategy_key] = (
                        reading,
                        Fired(
                            symbol=rule.strategy_key,
                            observed=reading.observed,
                            message=f"{name}. {reading.detail}",
                        ),
                    )
            return holding
        for line in self.targets(rule):
            reading = read(rule, line)
            if reading is None or not reading.holds:
                continue
            message = (
                name
                if rule.symbol
                else catalog.default_name(rule.condition, rule.value, line.symbol)
            )
            holding[line.symbol] = (
                reading,
                Fired(
                    symbol=line.symbol,
                    market_date=line.trade_date,
                    observed=reading.observed,
                    message=f"{message} ({reading.detail}).",
                ),
            )
        return holding

    def evaluate(
        self, rule: models.AlertRuleRead, previously: Sequence[str]
    ) -> tuple[list[str], list[Fired]]:
        """The symbols where the condition holds now, and the alerts that fire: those not
        holding at the previous check."""
        holding = self.readings(rule)
        fired = [event for symbol, (_, event) in holding.items() if symbol not in previously]
        return sorted(holding), fired
