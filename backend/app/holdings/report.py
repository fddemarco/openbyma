"""What the portfolio rules produce, shown on the Holdings page and in the weekly summary."""

import datetime
from typing import Literal

import pydantic

from app import models

Trend = str  # "up", "down" or "mixed"


class SleeveLine(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str
    label: str
    value_usd: float
    weight: float
    target: float
    drift: float = pydantic.Field(description="Weight - target, in fractions")
    outside_band: bool
    trade_usd: float | None = pydantic.Field(
        None, description="Buy (+) or sell (-) to get back to target, in the review week"
    )


class CapBreach(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    scope: Literal["position", "sector"]
    name: str
    weight: float
    cap: float


class Allocation(pydantic.BaseModel):
    """Drift from the target mix, concentration and the review calendar."""

    model_config = models.READ_CONFIG

    total_usd: float
    ccl: float | None = pydantic.Field(description="Pesos per dollar used to value peso assets")
    sleeves: list[SleeveLine]
    unassigned_usd: float = pydantic.Field(0, description="Holdings in no sleeve of the policy")
    usd_share: float | None
    usd_target: float | None
    breaches: list[CapBreach]
    review_due: bool
    next_review: datetime.date | None
    underweight: str | None = pydantic.Field(
        None, description="Sleeve furthest below target: where new cash and dividends go"
    )
    usd_return: float | None = pydantic.Field(
        None, description="Since purchase, of the holdings with a purchase date or cost"
    )
    benchmark_return: float | None = None
    benchmark: str


class PositionLine(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    name: str | None = None
    kind: models.HoldingKind
    sleeve: str
    currency: models.Currency
    price: float | None
    value_usd: float | None
    weight: float | None
    held_days: int | None = None
    peso_return: float | None = None
    usd_return: float | None = None
    ccl_effect: float | None = pydantic.Field(
        None, description="(1 + peso return) / (1 + USD return) - 1"
    )
    benchmark_return: float | None = None
    excess_return: float | None = pydantic.Field(None, description="USD return - benchmark's")
    trend: Trend | None = None
    target_price: float | None = None
    target_hit: bool = False
    thesis: str = ""
    consensus_upside: float | None = None
    consensus_adjusted: float | None = pydantic.Field(
        None, description="Analysts' implied upside minus the haircut"
    )
    dividend_yield: float | None = pydantic.Field(None, description="In percent, from Yahoo")
    dividend_tax_usd: float | None = pydantic.Field(
        None, description="Withholding and Ganancias on a year of dividends"
    )


class RouteCheck(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    byma_symbol: str
    us_symbol: str | None = None
    gap_to_median: float | None
    mep_gap: float | None = None
    expensive: bool


class Discipline(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    month_trades: int
    max_trades: int
    month_cost_usd: float
    cost_budget_usd: float
    realized_gains_usd: float
    realized_losses_usd: float
    realized_winners: int
    realized_losers: int
    winner_median_days: int | None
    losers_held_long: list[str] = pydantic.Field(
        default_factory=list, description="Losing holdings held longer than the median winner"
    )
    routes: list[RouteCheck] = pydantic.Field(default_factory=list)


class Review(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    as_of: datetime.date
    notes: list[str]
    allocation: Allocation | None
    positions: list[PositionLine]
    discipline: Discipline
