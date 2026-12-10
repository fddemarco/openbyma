"""What an alert can watch, in plain words, and one-click presets taken from the weekly
summary's rules, the portfolio rules and the strategies' failure rules."""

from typing import Literal

import pydantic

from app import models

Condition = models.AlertCondition
Unit = Literal["price", "fraction", "count"]
Scope = Literal["instrument", "strategy"]

STRONG_TREND_FROM_HIGH = 0.25


class ConditionInfo(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    condition: models.AlertCondition
    label: str
    description: str
    scope: Scope = "instrument"
    unit: Unit | None = pydantic.Field(None, description="Of the rule's value; null: no value")
    default: float | None = None
    needs_position: bool = pydantic.Field(False, description="Only fires on held instruments")
    needs_signals: bool = pydantic.Field(
        False, description="Needs the positive / neutral / negative indicator counts"
    )


class Preset(pydantic.BaseModel):
    """A ready-made alert: one click adds it for one instrument or all of My instruments."""

    model_config = models.READ_CONFIG

    key: str
    label: str
    description: str
    condition: models.AlertCondition
    value: float | None = None
    source: str = pydantic.Field(description="The rule of the app it comes from")


CONDITIONS = [
    ConditionInfo(
        condition=Condition.price_above,
        label="Price at or above",
        description="The latest close reaches the price (a sell target, a breakout level).",
        unit="price",
    ),
    ConditionInfo(
        condition=Condition.price_below,
        label="Price at or below",
        description="The latest close falls to the price (a buy target, a stop level).",
        unit="price",
    ),
    ConditionInfo(
        condition=Condition.move_up,
        label="Day gain of at least",
        description="The close is this much above the previous close.",
        unit="fraction",
        default=0.05,
    ),
    ConditionInfo(
        condition=Condition.move_down,
        label="Day fall of at least",
        description="The close is this much below the previous close.",
        unit="fraction",
        default=0.05,
    ),
    ConditionInfo(
        condition=Condition.trend_up,
        label="Trend turns up",
        description=(
            "The summary's trend rule: close above the 50-day average, and the 50-day above "
            "the 200-day."
        ),
    ),
    ConditionInfo(
        condition=Condition.trend_down,
        label="Trend turns down",
        description=(
            "The summary's trend rule reversed: close below the 50-day average, and the "
            "50-day below the 200-day."
        ),
    ),
    ConditionInfo(
        condition=Condition.strong_trend,
        label="Enters the strong trends list",
        description=(
            "The summary's strong-trend rule: above a rising 200-day average and at most this "
            "far below the 250-day high. A watchlist signal, not a buy signal."
        ),
        unit="fraction",
        default=STRONG_TREND_FROM_HIGH,
    ),
    ConditionInfo(
        condition=Condition.below_cost,
        label="Falls below your cost by",
        description=(
            "Held instruments: the close is this much under your average cost. A prompt to "
            "re-check the thesis as if buying today, not an automatic sell."
        ),
        unit="fraction",
        default=0.15,
        needs_position=True,
    ),
    ConditionInfo(
        condition=Condition.above_cost,
        label="Gains over your cost of",
        description="Held instruments: the close is this much over your average cost.",
        unit="fraction",
        default=0.25,
        needs_position=True,
    ),
    ConditionInfo(
        condition=Condition.target_hit,
        label="Reaches your target price",
        description=(
            "The portfolio rule on targets: the close reaches the target price saved on the "
            "holding. Review the thesis and the position size."
        ),
        needs_position=True,
    ),
    ConditionInfo(
        condition=Condition.signals_negative,
        label="Negative indicators, at least",
        description="At least this many of the decorrelated indicators read negative.",
        unit="count",
        default=4,
        needs_signals=True,
    ),
    ConditionInfo(
        condition=Condition.signals_mostly_positive,
        label="Indicators turn mostly positive",
        description="More than half of the counted indicators read positive.",
        needs_signals=True,
    ),
    ConditionInfo(
        condition=Condition.signals_mostly_negative,
        label="Indicators turn mostly negative",
        description="More than half of the counted indicators read negative.",
        needs_signals=True,
    ),
    ConditionInfo(
        condition=Condition.strategy_failed,
        label="Strategy fails its live check",
        description=(
            "A saved strategy's live track breaks its failure rule: a fall past its drawdown "
            "limit, or trailing the benchmark past its lag limit."
        ),
        scope="strategy",
    ),
]

INFO = {info.condition: info for info in CONDITIONS}

PRESETS = [
    Preset(
        key="strong_trend",
        label="Strong trend",
        description="Tell me when it enters the summary's strong trends list.",
        condition=Condition.strong_trend,
        value=STRONG_TREND_FROM_HIGH,
        source="Weekly summary: strong trends",
    ),
    Preset(
        key="trend_down",
        label="Trend turns down",
        description="Tell me when the summary's trend rule turns down.",
        condition=Condition.trend_down,
        source="Weekly summary: trend",
    ),
    Preset(
        key="big_fall",
        label="Day fall of 5%",
        description="Tell me about a single-day fall of 5% or more.",
        condition=Condition.move_down,
        value=0.05,
        source="Weekly summary: notable movers",
    ),
    Preset(
        key="below_cost",
        label="15% under my cost",
        description="Tell me when a holding is 15% under its average cost, to re-check it.",
        condition=Condition.below_cost,
        value=0.15,
        source="Portfolio rules: disposition check",
    ),
    Preset(
        key="target_hit",
        label="Target price reached",
        description="Tell me when a holding reaches its own target price.",
        condition=Condition.target_hit,
        source="Portfolio rules: target reviews",
    ),
    Preset(
        key="signals_negative",
        label="Indicators mostly negative",
        description="Tell me when most of the decorrelated indicators read negative.",
        condition=Condition.signals_mostly_negative,
        source="Indicator signals",
    ),
]


def value_text(condition: models.AlertCondition, value: float | None) -> str:
    unit = INFO[condition].unit
    if value is None or unit is None:
        return ""
    if unit == "fraction":
        return f"{value * 100:.1f}%".replace(".0%", "%")
    if unit == "count":
        return f"{value:.0f}"
    return f"{value:,.2f}"


def default_name(
    condition: models.AlertCondition,
    value: float | None,
    symbol: str | None,
    strategy_key: str | None = None,
) -> str:
    target = strategy_key if condition is Condition.strategy_failed else symbol or "My instruments"
    text = value_text(condition, value)
    return f"{target}: {INFO[condition].label.lower()}{' ' + text if text else ''}"
