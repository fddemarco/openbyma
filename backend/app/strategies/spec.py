"""An investment strategy: which assets, at what weights, and the rules that trade them.

Strategies are data, not code: every rule is a parameter here, so the detail page can
spell out exactly what a strategy does, and a backtest can replay it on past prices.
"""

import enum
import hashlib
import json
import re
from typing import Literal

import pydantic

from app import models

KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
CASH = "CASH"


class Universe(enum.StrEnum):
    holdings = "holdings"  # the user's holdings at today's values (CEDEARs as their US share)
    custom = "custom"  # the ``assets`` listed in the strategy
    blend = "blend"  # other strategies (``components``), each replayed as one asset


class Weighting(enum.StrEnum):
    given = "given"  # the listed weights (or the holdings' values)
    equal = "equal"  # 1/N across the assets other than cash
    inverse_volatility = "inverse_volatility"  # proportional to 1 / volatility
    hrp = "hrp"  # hierarchical risk parity (Lopez de Prado)


class Rebalance(enum.StrEnum):
    never = "never"
    calendar = "calendar"  # back to target on the first trading day of ``rebalance_months``
    band = "band"  # back to target when a weight is more than ``band`` away, checked monthly


class AssetWeight(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str = pydantic.Field(description="Yahoo ticker, or CASH")
    weight: float = pydantic.Field(ge=0, le=1)


class ComponentWeight(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str = pydantic.Field(description="Key of another strategy")
    weight: float = pydantic.Field(ge=0, le=1)


Strength = Literal["strong", "moderate", "speculative"]


class InvestmentStrategy(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str = pydantic.Field(description="Lowercase letters, digits and dashes")
    name: str = pydantic.Field(min_length=1, max_length=80)
    summary: str = pydantic.Field("", description="One sentence: what it does and why")
    universe: Universe = Universe.holdings
    assets: list[AssetWeight] = pydantic.Field(default_factory=list)
    components: list[ComponentWeight] = pydantic.Field(
        default_factory=list, description="The strategies a blend holds, with their weights"
    )
    weighting: Weighting = pydantic.Field(
        Weighting.given, description="How the assets other than cash share the portfolio"
    )
    risk_window: int = pydantic.Field(
        252, ge=20, le=756, description="Trading days of returns behind risk-based weights"
    )
    momentum_top: int | None = pydantic.Field(
        None, ge=1, le=20, description="Hold only this many assets with the best past return"
    )
    momentum_window: int = pydantic.Field(
        252, ge=20, le=504, description="Trading days the past return is measured over"
    )
    momentum_skip: int = pydantic.Field(
        0, ge=0, le=63, description="Most recent trading days left out of the past return"
    )
    target_volatility: float | None = pydantic.Field(
        None, ge=0.02, le=0.5, description="Scale the assets down to this annual volatility"
    )
    volatility_window: int = pydantic.Field(
        63, ge=20, le=504, description="Trading days behind the volatility estimate"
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
        0.006,
        ge=0,
        le=0.1,
        description="Cost of each trade, buys and sells alike, as a fraction of the amount traded",
    )
    failure_drawdown: float | None = pydantic.Field(
        None,
        gt=0,
        le=1,
        description="Incubation fails past this live drawdown; empty: the 95th percentile "
        "of the simulated drawdowns",
    )
    failure_lag: float | None = pydantic.Field(
        None, gt=0, le=1, description="Incubation fails this far behind the benchmark"
    )
    strength: Strength = "moderate"
    evidence: str = pydantic.Field("", description="What the research says about the idea")
    references: list[str] = pydantic.Field(default_factory=list)
    builtin: bool = False

    @pydantic.model_validator(mode="before")
    @classmethod
    def legacy_equal_weight(cls, data: object) -> object:
        """Strategies saved before ``weighting`` existed had an ``equal_weight`` flag."""
        if not isinstance(data, dict) or "equal_weight" not in data:
            return data
        fields = {key: value for key, value in data.items() if key != "equal_weight"}
        if data["equal_weight"] and "weighting" not in fields:
            fields["weighting"] = Weighting.equal
        return fields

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

    @pydantic.field_validator("components")
    @classmethod
    def lower_components(cls, components: list[ComponentWeight]) -> list[ComponentWeight]:
        return [
            ComponentWeight(key=component.key.strip().lower(), weight=component.weight)
            for component in components
        ]

    @pydantic.model_validator(mode="after")
    def custom_needs_assets(self) -> "InvestmentStrategy":
        if self.universe is Universe.custom and not self.assets:
            raise ValueError("a custom universe needs at least one asset")
        if self.universe is Universe.blend:
            if not self.components:
                raise ValueError("a blend needs at least one strategy")
            if any(component.key == self.key for component in self.components):
                raise ValueError("a blend can't hold itself")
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


def universe_step(strategy: InvestmentStrategy) -> str:
    match strategy.universe:
        case Universe.holdings:
            return (
                "Start from your holdings at today's values. CEDEARs are replayed as their US "
                "share, US holdings as themselves, cash as cash at 0% in dollars. Argentine "
                "stocks, bonds and other holdings have no dollar price history and are left out."
            )
        case Universe.custom:
            listed = ", ".join(
                f"{asset.symbol} {percent(asset.weight)}" for asset in strategy.assets
            )
            return f"Hold {listed}; weights are scaled to add up to 100%."
        case Universe.blend:
            listed = ", ".join(
                f"{component.key} {percent(component.weight)}" for component in strategy.components
            )
            return (
                f"Hold other strategies as if each were one fund: {listed}. Each one follows "
                "its own rules inside its share; weights are scaled to add up to 100%."
            )


def weighting_step(strategy: InvestmentStrategy) -> str | None:
    window = strategy.risk_window
    match strategy.weighting:
        case Weighting.given:
            return None
        case Weighting.equal:
            return "Ignore those weights: every asset other than cash gets the same share (1/N)."
        case Weighting.inverse_volatility:
            return (
                "Ignore those weights: each asset other than cash gets a share proportional to "
                f"1 / its volatility over the last {window} trading days, so calmer assets "
                "weigh more. Recomputed at every rebalance."
            )
        case Weighting.hrp:
            return (
                "Ignore those weights: hierarchical risk parity on the last "
                f"{window} trading days clusters assets that move together and splits the "
                "risk between clusters, then within them. Recomputed at every rebalance."
            )


def momentum_step(strategy: InvestmentStrategy) -> str | None:
    if not strategy.momentum_top:
        return None
    skip = (
        f", leaving out the last {strategy.momentum_skip} trading days"
        if strategy.momentum_skip
        else ""
    )
    return (
        f"At each check, keep only the {strategy.momentum_top} asset(s) with the best return "
        f"over the last {strategy.momentum_window} trading days{skip}; an asset whose return "
        "is negative is held as cash instead (absolute momentum). Until that much history "
        "exists every asset is kept."
    )


def describe(strategy: InvestmentStrategy) -> list[str]:
    """The strategy's rules in plain words, generated from its parameters."""
    steps = [universe_step(strategy)]
    steps += [
        step for step in (momentum_step(strategy), weighting_step(strategy)) if step is not None
    ]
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
    if strategy.target_volatility:
        steps.append(
            "At each check, estimate the portfolio's volatility over the last "
            f"{strategy.volatility_window} trading days; when it is above "
            f"{percent(strategy.target_volatility)} a year, scale every asset down in "
            "proportion and hold the rest as cash (never borrowing to scale up)."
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


RULE_FIELDS = frozenset(
    {
        "universe",
        "assets",
        "components",
        "weighting",
        "risk_window",
        "momentum_top",
        "momentum_window",
        "momentum_skip",
        "target_volatility",
        "volatility_window",
        "position_cap",
        "rebalance",
        "rebalance_months",
        "band",
        "trend_window",
        "cost_rate",
    }
)


def fingerprint(strategy: InvestmentStrategy) -> str:
    """A hash of the trading rules only: renaming or re-describing a strategy is not a new
    variant, changing any rule is."""
    rules = strategy.model_dump(mode="json", include=set(RULE_FIELDS))
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:16]
