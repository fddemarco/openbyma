"""An investment strategy: which assets, at what weights, and the rules that trade them.

Strategies are data, not code: every rule is a parameter here, so the detail page can
spell out exactly what a strategy does, and a backtest can replay it on past prices.
"""

import enum
import re
from typing import Literal

import pydantic

from app import models

KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
CASH = "CASH"


class Universe(enum.StrEnum):
    holdings = "holdings"  # the user's holdings at today's values (CEDEARs as their US share)
    custom = "custom"  # the ``assets`` listed in the strategy


class Rebalance(enum.StrEnum):
    never = "never"
    calendar = "calendar"  # back to target on the first trading day of ``rebalance_months``
    band = "band"  # back to target when a weight is more than ``band`` away, checked monthly


class AssetWeight(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str = pydantic.Field(description="Yahoo ticker, or CASH")
    weight: float = pydantic.Field(ge=0, le=1)


Strength = Literal["strong", "moderate", "speculative"]


class InvestmentStrategy(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str = pydantic.Field(description="Lowercase letters, digits and dashes")
    name: str = pydantic.Field(min_length=1, max_length=80)
    summary: str = pydantic.Field("", description="One sentence: what it does and why")
    universe: Universe = Universe.holdings
    assets: list[AssetWeight] = pydantic.Field(default_factory=list)
    equal_weight: bool = pydantic.Field(
        False, description="Ignore the weights: 1/N across the assets other than cash"
    )
    position_cap: float | None = pydantic.Field(
        None, gt=0, le=1, description="Largest weight of one asset; the excess goes to the others"
    )
    rebalance: Rebalance = Rebalance.never
    rebalance_months: list[int] = pydantic.Field(default_factory=lambda: [6, 12])
    band: float = pydantic.Field(0.05, gt=0, le=1)
    trend_window: int | None = pydantic.Field(
        None,
        ge=20,
        le=400,
        description="Hold an asset only above its average of this many days; else cash",
    )
    cost_rate: float = pydantic.Field(
        0.006, ge=0, le=0.1, description="Cost of each trade as a fraction of the amount traded"
    )
    strength: Strength = "moderate"
    evidence: str = pydantic.Field("", description="What the research says about the idea")
    references: list[str] = pydantic.Field(default_factory=list)
    builtin: bool = False

    @pydantic.field_validator("key", mode="before")
    @classmethod
    def lower_key(cls, key: object) -> object:
        return key.strip().lower() if isinstance(key, str) else key

    @pydantic.field_validator("key")
    @classmethod
    def valid_key(cls, key: str) -> str:
        if not KEY_PATTERN.match(key):
            raise ValueError("use 2-41 lowercase letters, digits and dashes")
        return key

    @pydantic.field_validator("rebalance_months")
    @classmethod
    def valid_months(cls, months: list[int]) -> list[int]:
        if any(month < 1 or month > 12 for month in months):
            raise ValueError("months go from 1 to 12")
        return sorted(set(months))

    @pydantic.field_validator("assets")
    @classmethod
    def upper_symbols(cls, assets: list[AssetWeight]) -> list[AssetWeight]:
        return [
            AssetWeight(symbol=asset.symbol.strip().upper(), weight=asset.weight)
            for asset in assets
        ]

    @pydantic.model_validator(mode="after")
    def custom_needs_assets(self) -> "InvestmentStrategy":
        if self.universe is Universe.custom and not self.assets:
            raise ValueError("a custom universe needs at least one asset")
        return self


MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def percent(value: float) -> str:
    return f"{value * 100:g}%"


def describe(strategy: InvestmentStrategy) -> list[str]:
    """The strategy's rules in plain words, generated from its parameters."""
    steps: list[str] = []
    if strategy.universe is Universe.holdings:
        steps.append(
            "Start from your holdings at today's values. CEDEARs are replayed as their US "
            "share, US holdings as themselves, cash as cash at 0% in dollars. Argentine "
            "stocks, bonds and other holdings have no dollar price history and are left out."
        )
    else:
        listed = ", ".join(f"{asset.symbol} {percent(asset.weight)}" for asset in strategy.assets)
        steps.append(f"Hold {listed}; weights are scaled to add up to 100%.")
    if strategy.equal_weight:
        steps.append("Ignore those weights: every asset other than cash gets the same share (1/N).")
    if strategy.position_cap:
        steps.append(
            f"No asset may weigh more than {percent(strategy.position_cap)}; the excess is "
            "spread over the others, and goes to cash when every asset is capped."
        )
    if strategy.trend_window:
        steps.append(
            f"On the first trading day of each check, an asset trading below its "
            f"{strategy.trend_window}-day average is sold and its weight held as cash until "
            "it closes above the average at a later check."
        )
    match strategy.rebalance:
        case Rebalance.never:
            steps.append("Never rebalance: weights drift with prices.")
        case Rebalance.calendar:
            months = (
                "every month"
                if len(strategy.rebalance_months) == len(MONTH_NAMES)
                else ", ".join(MONTH_NAMES[month - 1] for month in strategy.rebalance_months)
            )
            steps.append(f"Rebalance to the target weights on the first trading day of {months}.")
        case Rebalance.band:
            steps.append(
                "On the first trading day of every month, if any weight is more than "
                f"{strategy.band * 100:g} points from its target, rebalance everything to target."
            )
    steps.append(
        f"Every trade costs {percent(strategy.cost_rate)} of the amount traded "
        "(commission, market fees, VAT and spread)."
    )
    steps.append(
        "Prices are Yahoo's daily closes adjusted for dividends and splits, in US dollars: "
        "the CCL and Argentine taxes are not part of the replay."
    )
    return steps
