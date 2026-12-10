"""The weekly summary template: which sections, in what order, and the criteria behind them.

The template is edited from the web app and stored as JSON in the app database. The
defaults are sized for a one-page email that reads in 5-10 minutes.
"""

import enum
from typing import Literal

import pydantic

from app import holdings, models

HORIZONS = (10, 50, 100, 200)


class SectionKind(enum.StrEnum):
    overview = "overview"
    notable = "notable"
    divergence = "divergence"
    earnings = "earnings"
    fundamentals = "fundamentals"
    spreads = "spreads"
    allocation = "allocation"
    positions = "positions"
    discipline = "discipline"
    strategies = "strategies"
    trends = "trends"
    alerts = "alerts"


PORTFOLIO_KINDS = (SectionKind.allocation, SectionKind.positions, SectionKind.discipline)


class Section(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    kind: SectionKind
    enabled: bool = True
    title: str
    limit: int = pydantic.Field(8, ge=1, le=50, description="Rows in the section")


NotableRank = Literal["move", "volume", "breakout"]
Comparison = Literal["min", "max"]


class Criteria(pydantic.BaseModel):
    """How assets are picked, grouped and compared. Horizons are in trading days."""

    model_config = models.READ_CONFIG

    horizons: list[int] = pydantic.Field(default_factory=lambda: list(HORIZONS))
    benchmarks: list[str] = pydantic.Field(
        default_factory=lambda: ["SPY", "QQQ", "IWM", "DIA", "GLD", "SLV", "TLT", "SMH"]
    )
    min_dollar_volume: float = pydantic.Field(
        100_000_000, ge=0, description="Average US dollars traded per day over 50 days"
    )
    include_etfs: bool = False
    notable_by: NotableRank = "move"
    notable_horizon: int = pydantic.Field(10, ge=2, le=250)
    correlation_window: int = pydantic.Field(
        120, ge=20, le=500, description="Trading days of daily returns behind correlations"
    )
    group_correlation: float = pydantic.Field(
        0.75, ge=0, le=1, description="Notable assets this correlated are shown as one group"
    )
    divergence_horizon: int = pydantic.Field(10, ge=2, le=250)
    divergence_correlation: float = pydantic.Field(
        0.8, ge=0, le=1, description="Minimum correlation before the divergence horizon"
    )
    divergence_max_correlation: float = pydantic.Field(
        0.97, ge=0, le=1, description="Above this, pairs are share classes of one company"
    )
    divergence_min_z: float = pydantic.Field(
        2.0, ge=0, description="Return gap in standard deviations of the pair's spread"
    )
    earnings_lookback_days: int = pydantic.Field(7, ge=0, le=60)
    earnings_ahead_days: int = pydantic.Field(14, ge=0, le=90)
    spread_min_turnover: float = pydantic.Field(
        10_000_000, ge=0, description="Pesos traded on the day, for the CEDEAR spreads"
    )
    portfolio: holdings.Thresholds = pydantic.Field(default_factory=holdings.Thresholds)
    strategy_years: int = pydantic.Field(
        1, ge=1, le=20, description="Years the strategies section replays"
    )
    trend_from_high: float = pydantic.Field(
        0.25, ge=0, le=1, description="Strong trends: at most this far below the 250-day high"
    )


class Threshold(pydantic.BaseModel):
    """One fundamentals check: ``metric`` (a column of ``yahoo.fundamentals``) at most or
    at least ``value``. Yahoo gives ratios as fractions (0.15 = 15%), except
    ``debt_to_equity`` and ``dividend_yield``, which are in percent."""

    model_config = models.READ_CONFIG

    metric: str
    comparison: Comparison
    value: float


class Profile(pydantic.BaseModel):
    """A kind of company with its own fundamentals checks, matched on Yahoo's sector
    (and optionally industry words); the first matching profile wins."""

    model_config = models.READ_CONFIG

    key: str
    label: str
    sectors: list[str] = pydantic.Field(default_factory=list)
    industry_words: list[str] = pydantic.Field(default_factory=list)
    min_revenue_growth: float | None = pydantic.Field(
        None, description="Only companies growing revenue at least this fast"
    )
    checks: list[Threshold]


class Template(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    subject: str = "OpenBYMA weekly summary, {date}"
    intro: str = ""
    sections: list[Section]
    criteria: Criteria
    profiles: list[Profile]


def check(metric: str, comparison: Comparison, value: float) -> Threshold:
    return Threshold(metric=metric, comparison=comparison, value=value)


# Industry rules of thumb, meant as starting points to edit in the web app.
DEFAULT_PROFILES = [
    Profile(
        key="banks",
        label="Banks",
        sectors=["Financial Services"],
        industry_words=["Bank"],
        checks=[
            check("price_to_book", "max", 1.5),
            check("return_on_equity", "min", 0.10),
            check("trailing_pe", "max", 14),
            check("dividend_yield", "min", 2),
        ],
    ),
    Profile(
        key="growth",
        label="Growth (revenue +15% or more)",
        min_revenue_growth=0.15,
        checks=[
            check("peg_ratio", "max", 2),
            check("forward_pe", "max", 40),
            check("gross_margin", "min", 0.45),
            check("revenue_growth", "min", 0.15),
        ],
    ),
    Profile(
        key="tech",
        label="Technology and communication",
        sectors=["Technology", "Communication Services"],
        checks=[
            check("forward_pe", "max", 30),
            check("gross_margin", "min", 0.45),
            check("operating_margin", "min", 0.15),
            check("debt_to_equity", "max", 100),
        ],
    ),
    Profile(
        key="pharma",
        label="Healthcare and pharma",
        sectors=["Healthcare"],
        checks=[
            check("forward_pe", "max", 20),
            check("operating_margin", "min", 0.15),
            check("debt_to_equity", "max", 120),
            check("revenue_growth", "min", 0.03),
        ],
    ),
    Profile(
        key="consumer",
        label="Consumer goods",
        sectors=["Consumer Defensive", "Consumer Cyclical"],
        checks=[
            check("trailing_pe", "max", 25),
            check("operating_margin", "min", 0.10),
            check("debt_to_equity", "max", 150),
            check("dividend_yield", "min", 1.5),
        ],
    ),
    Profile(
        key="energy",
        label="Energy, materials and utilities",
        sectors=["Energy", "Basic Materials", "Utilities"],
        checks=[
            check("enterprise_to_ebitda", "max", 8),
            check("debt_to_equity", "max", 100),
            check("dividend_yield", "min", 3),
            check("free_cash_flow", "min", 0),
        ],
    ),
    Profile(
        key="value",
        label="Value (everything else)",
        checks=[
            check("trailing_pe", "max", 18),
            check("price_to_book", "max", 3),
            check("debt_to_equity", "max", 150),
            check("current_ratio", "min", 1),
        ],
    ),
]

DEFAULT_SECTIONS = [
    Section(kind=SectionKind.alerts, title="Your alerts this week", limit=15),
    Section(kind=SectionKind.allocation, title="Your allocation", limit=10),
    Section(kind=SectionKind.positions, title="Your holdings", limit=15),
    Section(kind=SectionKind.overview, title="Markets at a glance", limit=10),
    Section(kind=SectionKind.notable, title="Notable movers", limit=8),
    Section(kind=SectionKind.trends, title="Strong trends (watchlist, not a buy list)", limit=8),
    Section(kind=SectionKind.divergence, title="Correlated pairs that diverge", limit=5),
    Section(kind=SectionKind.earnings, title="Earnings", limit=8),
    Section(kind=SectionKind.fundamentals, title="Fundamentals", limit=5),
    Section(kind=SectionKind.spreads, title="CEDEAR spreads", limit=5),
    Section(kind=SectionKind.discipline, title="Trading discipline", limit=10),
    Section(kind=SectionKind.strategies, title="Strategies compared", limit=8),
]


def default_template() -> Template:
    return Template(
        sections=[section.model_copy() for section in DEFAULT_SECTIONS],
        criteria=Criteria(),
        profiles=[profile.model_copy(deep=True) for profile in DEFAULT_PROFILES],
    )


def with_new_sections(spec: Template) -> Template:
    """Add the default sections a template saved before they existed, at their default place."""
    present = {section.kind for section in spec.sections}
    sections = list(spec.sections)
    for index, default in enumerate(DEFAULT_SECTIONS):
        if default.kind not in present:
            sections.insert(min(index, len(sections)), default.model_copy())
    return spec.model_copy(update={"sections": sections})


def profile_for(
    profiles: list[Profile], sector: str | None, industry: str | None, growth: float | None
) -> Profile | None:
    """The first profile whose sector, industry words and growth floor all match."""
    for profile in profiles:
        if profile.sectors and sector not in profile.sectors:
            continue
        if profile.industry_words and not any(
            word.lower() in (industry or "").lower() for word in profile.industry_words
        ):
            continue
        if profile.min_revenue_growth is not None and (
            growth is None or growth < profile.min_revenue_growth
        ):
            continue
        return profile
    return None


# Columns of yahoo.fundamentals a check can use, with the unit Yahoo gives them in.
METRICS = {
    "trailing_pe": "P/E (trailing)",
    "forward_pe": "P/E (forward)",
    "peg_ratio": "PEG",
    "price_to_book": "Price / book",
    "price_to_sales": "Price / sales",
    "enterprise_to_ebitda": "EV / EBITDA",
    "revenue_growth": "Revenue growth (fraction)",
    "earnings_growth": "Earnings growth (fraction)",
    "gross_margin": "Gross margin (fraction)",
    "operating_margin": "Operating margin (fraction)",
    "profit_margin": "Profit margin (fraction)",
    "return_on_equity": "Return on equity (fraction)",
    "return_on_assets": "Return on assets (fraction)",
    "debt_to_equity": "Debt / equity (%)",
    "current_ratio": "Current ratio",
    "free_cash_flow": "Free cash flow (USD)",
    "dividend_yield": "Dividend yield (%)",
    "payout_ratio": "Payout ratio (fraction)",
    "beta": "Beta",
}
