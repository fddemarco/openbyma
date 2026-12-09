"""The written investment policy: target mix, rebalancing band, caps and review calendar.

Defaults follow "Evidence-based portfolio practices for a personal investor": a 5-point
band checked twice a year (Vanguard 2010), a 5% single-stock and 25% sector cap for the
picks outside a broad index core (practitioner conventions, not research results).
"""

import math

import pydantic

from app import models

SUM_TOLERANCE = 0.001


class Sleeve(pydantic.BaseModel):
    """A bucket of the target mix; each holding names its sleeve by ``key``."""

    model_config = models.READ_CONFIG

    key: str = pydantic.Field(min_length=1)
    label: str
    target: float = pydantic.Field(ge=0, le=1, description="Fraction of the portfolio")


class Policy(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    sleeves: list[Sleeve] = pydantic.Field(default_factory=lambda: list(DEFAULT_SLEEVES))
    band: float = pydantic.Field(
        0.05, ge=0, le=1, description="Rebalance a sleeve this far from its target"
    )
    usd_target: float | None = pydantic.Field(
        None, ge=0, le=1, description="Share of the portfolio in dollar assets"
    )
    position_cap: float = pydantic.Field(
        0.05, ge=0, le=1, description="Largest share of one stock outside the core"
    )
    sector_cap: float = pydantic.Field(0.25, ge=0, le=1, description="Largest share of a sector")
    core: list[str] = pydantic.Field(
        default_factory=lambda: ["SPY", "QQQ", "DIA", "IWM", "EEM", "EFA", "VT", "ACWI"],
        description="Broad index funds, exempt from the position and sector caps",
    )
    benchmark: str = pydantic.Field("SPY", description="Yahoo ticker the picks are judged against")
    review_months: list[int] = pydantic.Field(
        default_factory=lambda: [6, 12],
        description="Rebalancing trades are suggested in the first week of these months",
    )
    max_trades_per_month: int = pydantic.Field(4, ge=0)
    trade_cost_rate: float = pydantic.Field(
        0.006,
        ge=0,
        le=1,
        description="All-in cost of a trade without recorded fees, as a fraction of its amount",
    )
    max_monthly_cost: float = pydantic.Field(
        0.002, ge=0, le=1, description="Trading costs per month, as a fraction of the portfolio"
    )
    planned_buys: list[str] = pydantic.Field(
        default_factory=list, description="CEDEARs you plan to buy, checked for the cheapest route"
    )
    fallback_ccl: float | None = pydantic.Field(
        None, gt=0, description="Pesos per dollar when no CEDEAR spreads are loaded"
    )

    @pydantic.field_validator("review_months")
    @classmethod
    def valid_months(cls, months: list[int]) -> list[int]:
        if any(month < 1 or month > 12 for month in months):
            raise ValueError("months go from 1 to 12")
        return sorted(set(months))

    @pydantic.model_validator(mode="after")
    def targets_add_up(self) -> "Policy":
        keys = [sleeve.key for sleeve in self.sleeves]
        if len(set(keys)) != len(keys):
            raise ValueError("sleeve keys must be unique")
        total = sum(sleeve.target for sleeve in self.sleeves)
        if self.sleeves and not math.isclose(total, 1, abs_tol=SUM_TOLERANCE):
            raise ValueError(f"sleeve targets add up to {total:.1%}, not 100%")
        return self


DEFAULT_SLEEVES = (
    Sleeve(key="local_stocks", label="Argentine stocks", target=0.10),
    Sleeve(key="cedears", label="CEDEARs and US stocks", target=0.50),
    Sleeve(key="bonds", label="Bonds", target=0.25),
    Sleeve(key="cash", label="Cash", target=0.15),
)


class Thresholds(pydantic.BaseModel):
    """Criteria of the portfolio sections of the weekly summary."""

    model_config = models.READ_CONFIG

    route_max_gap: float = pydantic.Field(
        0.03, ge=0, le=1, description="Flag a planned buy whose implied CCL is this far above"
    )
    dividend_min_yield: float = pydantic.Field(
        2.0, ge=0, description="Flag holdings yielding at least this, in percent"
    )
    dividend_withholding: float = pydantic.Field(
        0.30, ge=0, le=1, description="US withholding on dividends (no tax treaty)"
    )
    dividend_local_tax: float = pydantic.Field(
        0.0, ge=0, le=1, description="Ganancias on dividends; confirm the rate with a contador"
    )
    consensus_haircut: float = pydantic.Field(
        0.15, ge=0, le=1, description="Taken off the analysts' implied upside (Bradshaw et al.)"
    )
