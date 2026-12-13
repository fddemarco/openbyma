"""Response models of the ticker comparison: merged price and indicator lines, pairs."""

import datetime
import enum

import pydantic

from app import indicators
from app import models as app_models


class PriceCurrency(enum.StrEnum):
    """What the compared prices are expressed in."""

    ars = "ARS"  # pesos; dollar lines are converted at the MEP of the day
    usd = "USD"  # dollars at the MEP of the day; dollar lines as quoted


class LinePoint(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    trade_date: datetime.date
    value: float


class TickerLine(pydantic.BaseModel):
    """One ticker's series on a merged chart."""

    model_config = app_models.READ_CONFIG

    symbol: str
    points: list[LinePoint]


class IndicatorLines(pydantic.BaseModel):
    """One indicator column for every compared ticker, ready to draw on one chart."""

    model_config = app_models.READ_CONFIG

    column: str
    lines: list[TickerLine]


class CorrelationCell(pydantic.BaseModel):
    """Correlation of two tickers' daily returns over the days both traded."""

    model_config = app_models.READ_CONFIG

    first: str
    second: str
    correlation: float | None
    observations: int


class Better(enum.StrEnum):
    """Which way a fundamental reads as better (the members avoid ``str.lower``)."""

    more = "higher"
    less = "lower"


class FundamentalUnit(enum.StrEnum):
    ratio = "ratio"  # a plain multiple (P/E 12.5)
    fraction = "fraction"  # 0.12 = 12 %
    percent = "percent"  # already in percent (Yahoo's dividend yield, debt to equity)
    money = "money"  # in the listing's currency


class FundamentalMetric(pydantic.BaseModel):
    """A column of ``yahoo.fundamentals`` shown in the comparison."""

    model_config = app_models.READ_CONFIG

    key: str
    label: str
    unit: FundamentalUnit
    better: Better | None = None
    definition: str


class MetricValue(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    key: str
    value: float | None


class FundamentalSnapshot(pydantic.BaseModel):
    """The newest Yahoo profile of a compared ticker.

    ``source_symbol`` is the Yahoo ticker the profile was read from: the US share of a
    CEDEAR, or ``<symbol>.BA`` for a local stock.
    """

    model_config = app_models.READ_CONFIG

    symbol: str
    source_symbol: str
    as_of: datetime.date
    name: str | None
    sector: str | None
    industry: str | None
    currency: str | None
    values: list[MetricValue]


class TickerComparison(pydantic.BaseModel):
    """Several tickers side by side over the same days."""

    model_config = app_models.READ_CONFIG

    symbols: list[str]
    settlement: str
    currency: PriceCurrency
    start: datetime.date | None = pydantic.Field(
        description="First day every found ticker has a price; prices are rebased to 100 there"
    )
    prices: list[TickerLine]
    latest: list[indicators.IndicatorBar] = pydantic.Field(
        description="The newest bar with indicators of each ticker (empty before the "
        "indicators pipeline has run)"
    )
    correlations: list[CorrelationCell]
    fundamental_metrics: list[FundamentalMetric]
    fundamentals: list[FundamentalSnapshot]
    comparable_columns: list[str] = pydantic.Field(
        description="Indicator columns without price or volume units, which can share one chart"
    )
    missing: list[str] = pydantic.Field(description="Requested tickers with no prices")
    usd_unavailable: bool = pydantic.Field(
        False, description="Dollar prices asked for but no MEP rate is loaded (run dbt)"
    )


class PairPoint(pydantic.BaseModel):
    """One day of a pair: both prices, their ratio and its rolling statistics."""

    model_config = app_models.READ_CONFIG

    trade_date: datetime.date
    first: float = pydantic.Field(description="First ticker rebased to 100 on the first day")
    second: float = pydantic.Field(description="Second ticker rebased to 100 on the first day")
    ratio: float = pydantic.Field(description="First price over second price")
    ratio_mean: float | None = pydantic.Field(description="Rolling mean of the ratio")
    ratio_upper: float | None = pydantic.Field(description="Rolling mean plus two deviations")
    ratio_lower: float | None = pydantic.Field(description="Rolling mean minus two deviations")
    gap: float | None = pydantic.Field(description="Ratio over its rolling mean, minus 1")
    zscore: float | None = pydantic.Field(description="Ratio minus its mean, in deviations")
    spread: float | None = pydantic.Field(
        description="log first - hedge ratio x log second - intercept (the cointegration residual)"
    )
    correlation: float | None = pydantic.Field(description="Rolling correlation of returns")
    beta: float | None = pydantic.Field(description="Rolling beta of the first on the second")


class PairStats(pydantic.BaseModel):
    """The latest readings of a pair and the fits over the whole period."""

    model_config = app_models.READ_CONFIG

    observations: int
    ratio: float | None
    ratio_mean: float | None
    gap: float | None
    typical_gap: float | None = pydantic.Field(
        description="Mean absolute gap over the period: how far the ratio usually strays "
        "from its average"
    )
    zscore: float | None
    correlation: float | None = pydantic.Field(description="Correlation over the whole period")
    beta: float | None = pydantic.Field(description="Beta over the whole period")
    hedge_ratio: float | None = pydantic.Field(description="Slope of log first on log second")
    intercept: float | None
    spread_zscore: float | None = pydantic.Field(
        description="Latest cointegration residual in standard deviations"
    )
    half_life: float | None = pydantic.Field(
        description="Bars for the residual to close half its distance to zero (AR(1) fit)"
    )
    cointegration_pvalue: float | None = pydantic.Field(
        description="Engle-Granger test; low (under 0.05) means the two move back together"
    )
    relative_strength_20: float | None = pydantic.Field(
        description="Change of the ratio over the last 20 shared days"
    )
    relative_strength_60: float | None = pydantic.Field(
        description="Change of the ratio over the last 60 shared days"
    )


class PairAnalysis(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    first: str
    second: str
    settlement: str
    currency: PriceCurrency
    window: int
    stats: PairStats
    points: list[PairPoint]
