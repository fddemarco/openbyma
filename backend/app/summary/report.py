"""What the builder fills in: one model per summary section, rendered by ``render``."""

import datetime

import pydantic

from app import cedears, holdings, models, strategies
from app.summary import template

Trend = str  # "up", "down" or "mixed"


class AssetLine(pydantic.BaseModel):
    """An asset's latest close and its returns over each horizon of the template."""

    model_config = models.READ_CONFIG

    symbol: str
    name: str | None = None
    close: float
    returns: list[float | None] = pydantic.Field(
        description="Simple return over each horizon, in the template's order"
    )
    trend: Trend = pydantic.Field(
        description="up: close above the 50-day average, above the 200-day; down: the reverse"
    )
    dollar_volume: float | None = None
    volume_ratio: float | None = pydantic.Field(
        None, description="Average volume over 10 days / over 100 days"
    )
    move_z: float | None = pydantic.Field(
        None, description="Return over the notable horizon in standard deviations"
    )
    from_high: float | None = pydantic.Field(None, description="Close / 250-day high - 1")
    from_low: float | None = pydantic.Field(None, description="Close / 250-day low - 1")
    above_long_average: bool | None = pydantic.Field(
        None, description="Close above the 200-day average"
    )
    long_average_rising: bool | None = pydantic.Field(
        None, description="200-day average higher than 20 trading days earlier"
    )
    currency: str = "USD"


class AssetGroup(pydantic.BaseModel):
    """A notable asset and the notable assets that move with it."""

    model_config = models.READ_CONFIG

    leader: AssetLine
    members: list[AssetLine] = pydantic.Field(default_factory=list)


class Divergence(pydantic.BaseModel):
    """Two assets correlated before the horizon whose returns parted during it."""

    model_config = models.READ_CONFIG

    leader: str
    laggard: str
    leader_name: str | None = None
    laggard_name: str | None = None
    correlation: float
    leader_return: float
    laggard_return: float
    z_score: float


class EarningsLine(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    name: str | None = None
    earnings_at: datetime.datetime
    eps_estimate: float | None = None
    eps_reported: float | None = None
    surprise_pct: float | None = None


class CheckResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    metric: str
    comparison: template.Comparison
    threshold: float
    value: float | None
    passed: bool | None = pydantic.Field(description="None when Yahoo has no value")


class FundamentalLine(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    name: str | None = None
    sector: str | None = None
    profile: str | None = pydantic.Field(description="Label of the matching profile")
    checks: list[CheckResult]
    passed: int
    known: int
    trend: Trend | None = None


class SpreadsBlock(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    trade_date: datetime.date | None
    median_ccl: float | None
    cheapest: list[cedears.Spread]
    priciest: list[cedears.Spread]


class SectionReport(pydantic.BaseModel):
    """One section as filled in; only the field of its kind is set."""

    model_config = models.READ_CONFIG

    kind: template.SectionKind
    title: str
    notes: list[str] = pydantic.Field(
        default_factory=list, description="Why the section is short or empty"
    )
    assets: list[AssetLine] = pydantic.Field(default_factory=list)
    groups: list[AssetGroup] = pydantic.Field(default_factory=list)
    divergences: list[Divergence] = pydantic.Field(default_factory=list)
    recent_earnings: list[EarningsLine] = pydantic.Field(default_factory=list)
    upcoming_earnings: list[EarningsLine] = pydantic.Field(default_factory=list)
    fundamentals: list[FundamentalLine] = pydantic.Field(default_factory=list)
    screen: list[FundamentalLine] = pydantic.Field(default_factory=list)
    spreads: SpreadsBlock | None = None
    allocation: holdings.Allocation | None = None
    positions: list[holdings.PositionLine] = pydantic.Field(default_factory=list)
    discipline: holdings.Discipline | None = None
    backtests: list[strategies.StrategyBacktest] = pydantic.Field(default_factory=list)
    incubations: list[strategies.Incubation] = pydantic.Field(
        default_factory=list, description="Live tracks of the saved strategies"
    )
    alerts: list[models.AlertEventRead] = pydantic.Field(
        default_factory=list, description="Alerts that fired in the last week"
    )


class Summary(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    as_of: datetime.date | None = pydantic.Field(description="Latest US trading day loaded")
    subject: str
    intro: str
    horizons: list[int]
    sections: list[SectionReport]
    app_url: str | None = pydantic.Field(None, description="Links to rules and strategies")
