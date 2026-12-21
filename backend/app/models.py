import datetime
import enum
from typing import Any, Protocol

import pendulum
import pydantic
import sqlalchemy
import sqlmodel
from sqlmodel import _compat


def utcnow() -> datetime.datetime:
    # Stored through SQLAlchemy, hence the stdlib annotation; the value is a pendulum DateTime.
    return pendulum.now("UTC")


class PipelineBase(sqlmodel.SQLModel):
    name: str = sqlmodel.Field(index=True, unique=True)
    source: str = sqlmodel.Field(description="Key in app.etl.registry.SOURCES")
    dataset: str = sqlmodel.Field(default="raw", description="DuckDB schema to load into")
    enabled: bool = True
    params: dict[str, Any] = sqlmodel.Field(
        default_factory=dict, sa_column=sqlmodel.Column(sqlmodel.JSON)
    )


class Pipeline(PipelineBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    created_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class PipelineCreate(PipelineBase):
    pass


class PipelineUpdate(sqlmodel.SQLModel):
    name: str | None = None
    source: str | None = None
    dataset: str | None = None
    enabled: bool | None = None
    params: dict[str, Any] | None = None


# Fields with defaults are always present in responses, so the OpenAPI schema marks
# them required (non-optional TS types). SQLModel types `model_config` as its own
# TypedDict, only importable from sqlmodel._compat.
READ_CONFIG = pydantic.ConfigDict(json_schema_serialization_defaults_required=True)
SQLMODEL_READ_CONFIG = _compat.SQLModelConfig(json_schema_serialization_defaults_required=True)


class HasId(Protocol):
    """Any table model with an autoincrement primary key."""

    id: int | None


class Owned(Protocol):
    """A row that belongs to one user."""

    id: int | None
    user_id: int | None


def require_id(model: HasId) -> int:
    """The primary key of a saved row (``id`` is ``None`` until the row is committed)."""
    if model.id is None:
        raise ValueError(f"{type(model).__name__} has no id yet; commit and refresh it first")
    return model.id


class PipelineRead(PipelineBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int
    created_at: datetime.datetime


class RunStatus(enum.StrEnum):
    pending = "pending"
    running = "running"
    success = "success"
    # Finished, but some requested data was not loaded (see the run's warnings).
    partial = "partial"
    failed = "failed"


class DateRange(sqlmodel.SQLModel):
    """Inclusive market-date range (request body of recovery runs)."""

    start: datetime.date
    end: datetime.date | None = None


class RunTrigger(enum.StrEnum):
    app = "app"  # the Run button or the API
    cli = "cli"  # make byma-candles, make yahoo, ...
    github = "github"  # the weekly workflow (scheduled or started by hand)
    schedule = "schedule"  # the API's daily chain (DAILY_RUN_AT, or Run now on Pipelines)


class RunBase(sqlmodel.SQLModel):
    pipeline_id: int = sqlmodel.Field(foreign_key="pipeline.id", index=True)
    status: RunStatus = RunStatus.pending
    trigger: RunTrigger = sqlmodel.Field(
        default=RunTrigger.app, sa_column_kwargs={"server_default": "app"}
    )
    recover_from: datetime.date | None = sqlmodel.Field(
        default=None, description="Recovery run: reload this market-date range, cursors untouched"
    )
    recover_to: datetime.date | None = None
    started_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)
    finished_at: datetime.datetime | None = None
    rows_loaded: int | None = None
    error: str | None = None
    warnings: list[str] = sqlmodel.Field(
        default_factory=list,
        sa_column=sqlmodel.Column(sqlmodel.JSON, nullable=False, server_default="[]"),
        description="WARNING log messages emitted during the run",
    )
    logs_url: str | None = sqlmodel.Field(
        default=None, description="The run's logs in Google Cloud's Logs Explorer (on Cloud Run)"
    )


class Run(RunBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)


class RunRead(RunBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int


class MappingOrigin(enum.StrEnum):
    auto = "auto"  # from BYMA's security profile (or guessed), refreshed by every sync
    manual = "manual"  # edited by the user, never overwritten


class CedearMappingBase(sqlmodel.SQLModel):
    us_symbol: str = sqlmodel.Field(description="Yahoo ticker of the underlying, e.g. BRK-B")
    ratio: float | None = sqlmodel.Field(
        default=None,
        description="CEDEARs per underlying share (20 means 20 CEDEARs = 1 share)",
    )
    ratio_estimated: bool = sqlmodel.Field(
        default=False,
        description="The ratio was inferred from prices (US close / CEDEAR USD close)",
    )


class CedearMapping(CedearMappingBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    byma_symbol: str = sqlmodel.Field(
        index=True, unique=True, description="CEDEAR ticker (pesos line)"
    )
    name: str | None = sqlmodel.Field(default=None, description="Underlying company, from BYMA")
    exchange: str | None = sqlmodel.Field(
        default=None, description="Underlying's market, from BYMA"
    )
    origin: MappingOrigin = MappingOrigin.auto
    updated_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class CedearMappingUpdate(CedearMappingBase):
    pass


class CedearMappingRead(CedearMappingBase):
    model_config = SQLMODEL_READ_CONFIG

    byma_symbol: str
    name: str | None
    exchange: str | None
    origin: MappingOrigin
    updated_at: datetime.datetime


class UserSettings(sqlmodel.SQLModel):
    """Where a user's alerts and weekly summary go."""

    telegram_chat_id: str | None = sqlmodel.Field(
        default=None, description="Telegram chat the bot posts your alerts to (your user id)"
    )
    email_recipients: list[str] = sqlmodel.Field(
        default_factory=list,
        sa_column=sqlmodel.Column(sqlmodel.JSON, nullable=False, server_default="[]"),
        description="Addresses for your alerts and summary; empty: your sign-in address",
    )
    weekly_summary: bool = sqlmodel.Field(
        default=True, description="Email the weekly summary on Saturdays"
    )


class User(UserSettings, table=True):
    """Someone who signs in to the user app with a Google account (through IAP)."""

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    email: str = sqlmodel.Field(index=True, unique=True)
    subject: str | None = sqlmodel.Field(
        default=None, description="The Google account's stable id, from IAP"
    )
    created_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class UserSettingsUpdate(sqlmodel.SQLModel):
    telegram_chat_id: str | None = None
    email_recipients: list[str] = []
    weekly_summary: bool = True


class UserRead(sqlmodel.SQLModel):
    model_config = SQLMODEL_READ_CONFIG

    id: int
    email: str
    telegram_chat_id: str | None
    email_recipients: list[str]
    weekly_summary: bool


class SummaryTemplateRow(sqlmodel.SQLModel, table=True):
    """The weekly summary template edited in the web app (one row, JSON of
    ``app.summary.Template``), so the local app and the weekly job share it."""

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    template: dict[str, Any] = sqlmodel.Field(
        default_factory=dict, sa_column=sqlmodel.Column(sqlmodel.JSON)
    )
    updated_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class Currency(enum.StrEnum):
    ARS = "ARS"
    USD = "USD"


class HoldingKind(enum.StrEnum):
    byma = "byma"  # priced in pesos on BYMA: an Argentine stock or a CEDEAR
    us = "us"  # a US ticker priced by Yahoo, in dollars
    cash = "cash"  # quantity is the amount, in ``currency``
    other = "other"  # bonds, funds...: priced by hand (``manual_price``)


class HoldingBase(sqlmodel.SQLModel):
    symbol: str = sqlmodel.Field(description="BYMA ticker (GGAL, AAPL), Yahoo ticker, or a label")
    kind: HoldingKind = HoldingKind.byma
    sleeve: str = sqlmodel.Field(description="Key of a sleeve of the target mix")
    quantity: float = sqlmodel.Field(gt=0)
    currency: Currency = sqlmodel.Field(
        default=Currency.ARS,
        description="Of prices and cash; BYMA holdings are in pesos, US ones in dollars",
    )
    cost_price: float | None = sqlmodel.Field(default=None, ge=0, description="Price paid per unit")
    bought_on: datetime.date | None = None
    manual_price: float | None = sqlmodel.Field(
        default=None, ge=0, description="Overrides the market price (bonds, funds)"
    )
    sector: str | None = sqlmodel.Field(default=None, description="Overrides Yahoo's sector")
    target_price: float | None = sqlmodel.Field(
        default=None, ge=0, description="Your own price target: reaching it prompts a review"
    )
    thesis: str = sqlmodel.Field(
        default="", description="Why you hold it, repeated in target reviews"
    )


class Holding(HoldingBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    updated_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class HoldingCreate(HoldingBase):
    pass


class HoldingRead(HoldingBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int
    updated_at: datetime.datetime


class TradeSide(enum.StrEnum):
    buy = "buy"
    sell = "sell"


class TradeBase(sqlmodel.SQLModel):
    trade_date: datetime.date
    symbol: str
    side: TradeSide
    quantity: float = sqlmodel.Field(gt=0)
    price: float = sqlmodel.Field(ge=0)
    currency: Currency = Currency.ARS
    fees: float = sqlmodel.Field(
        default=0, ge=0, description="Commission, market fees and VAT paid"
    )
    cost_price: float | None = sqlmodel.Field(
        default=None, ge=0, description="Sells: average price paid, for the realized result"
    )
    bought_on: datetime.date | None = sqlmodel.Field(
        default=None, description="Sells: when the lot was bought"
    )


class Trade(TradeBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)


class TradeCreate(TradeBase):
    pass


class TradeRead(TradeBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int


class PortfolioPolicyRow(sqlmodel.SQLModel, table=True):
    """The investment policy (target mix, bands, caps; one row, JSON of
    ``app.holdings.Policy``), shared by the local app and the weekly job."""

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    policy: dict[str, Any] = sqlmodel.Field(
        default_factory=dict, sa_column=sqlmodel.Column(sqlmodel.JSON)
    )
    updated_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class StrategyRow(sqlmodel.SQLModel, table=True):
    """A strategy the user defined (JSON of ``app.strategies.InvestmentStrategy``)."""

    __table_args__ = (sqlalchemy.Index("uq_strategyrow_user_key", "user_id", "key", unique=True),)

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    key: str = sqlmodel.Field(index=True)
    strategy: dict[str, Any] = sqlmodel.Field(
        default_factory=dict, sa_column=sqlmodel.Column(sqlmodel.JSON)
    )
    updated_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class StrategyTrialRow(sqlmodel.SQLModel, table=True):
    """A distinct set of strategy rules that was backtested (for the deflated Sharpe ratio)."""

    __table_args__ = (
        sqlalchemy.Index(
            "uq_strategytrialrow_user_fingerprint", "user_id", "fingerprint", unique=True
        ),
    )

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    fingerprint: str = sqlmodel.Field(index=True)
    created_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class StrategyIncubationRow(sqlmodel.SQLModel, table=True):
    """When a custom strategy's current rules were saved: its live track starts that day."""

    __table_args__ = (
        sqlalchemy.Index("uq_strategyincubationrow_user_key", "user_id", "key", unique=True),
    )

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    key: str = sqlmodel.Field(index=True)
    fingerprint: str
    started_on: datetime.date
    # A holdings strategy's starting weights (asset -> dollar value) on started_on, so the
    # live track replays the holdings of that day, not today's.
    weights: dict[str, float] | None = sqlmodel.Field(
        default=None, sa_column=sqlmodel.Column(sqlmodel.JSON, nullable=True)
    )


class Market(enum.StrEnum):
    byma = "byma"  # BYMA candles, in pesos (stocks and CEDEARs)
    us = "us"  # Yahoo candles, in dollars


class WatchedInstrumentBase(sqlmodel.SQLModel):
    symbol: str = sqlmodel.Field(description="BYMA or Yahoo ticker")
    market: Market = Market.byma
    note: str = ""


class WatchedInstrument(WatchedInstrumentBase, table=True):
    """An instrument tracked on My instruments without holding or trading it."""

    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    added_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)


class WatchedInstrumentCreate(WatchedInstrumentBase):
    pass


class WatchedInstrumentRead(WatchedInstrumentBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int
    added_at: datetime.datetime


class AlertCondition(enum.StrEnum):
    price_above = "price_above"
    price_below = "price_below"
    move_up = "move_up"
    move_down = "move_down"
    trend_up = "trend_up"
    trend_down = "trend_down"
    strong_trend = "strong_trend"
    below_cost = "below_cost"
    above_cost = "above_cost"
    target_hit = "target_hit"
    signals_negative = "signals_negative"
    signals_mostly_positive = "signals_mostly_positive"
    signals_mostly_negative = "signals_mostly_negative"
    volume_spike = "volume_spike"
    above_average = "above_average"
    below_average = "below_average"
    golden_cross = "golden_cross"
    death_cross = "death_cross"
    strategy_failed = "strategy_failed"


class AlertRuleBase(sqlmodel.SQLModel):
    name: str = sqlmodel.Field(
        default="", description="Shown in the app and the email; blank: generated"
    )
    condition: AlertCondition
    symbol: str | None = sqlmodel.Field(
        default=None, description="One instrument; null: every instrument on My instruments"
    )
    market: Market = Market.byma
    strategy_key: str | None = sqlmodel.Field(default=None, description="For strategy_failed")
    value: float | None = sqlmodel.Field(
        default=None, description="Price, fraction (0.05 = 5%) or count, depending on condition"
    )
    email: bool = sqlmodel.Field(default=True, description="Also listed in the weekly email")
    enabled: bool = True
    origin: str = sqlmodel.Field(default="manual", description="Where the alert was added from")


class AlertRule(AlertRuleBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    created_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow)
    checked_at: datetime.datetime | None = None
    holding: list[str] = sqlmodel.Field(
        default_factory=list,
        sa_column=sqlmodel.Column(sqlmodel.JSON, nullable=False, server_default="[]"),
        description="Symbols whose condition held at the last check (alerts fire on entry)",
    )


class AlertRuleCreate(AlertRuleBase):
    pass


class AlertRuleRead(AlertRuleBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int
    created_at: datetime.datetime
    checked_at: datetime.datetime | None
    holding: list[str]


class AlertEventBase(sqlmodel.SQLModel):
    rule_id: int = sqlmodel.Field(index=True)
    rule_name: str
    condition: AlertCondition
    symbol: str = sqlmodel.Field(index=True, description="Instrument, or the strategy key")
    market_date: datetime.date | None = sqlmodel.Field(
        default=None, description="Date of the data that fired it"
    )
    observed: float | None = sqlmodel.Field(
        default=None, description="The value that crossed the rule"
    )
    message: str
    seen: bool = False


class AlertEvent(AlertEventBase, table=True):
    id: int | None = sqlmodel.Field(default=None, primary_key=True)
    user_id: int | None = sqlmodel.Field(default=None, foreign_key="user.id", index=True)
    created_at: datetime.datetime = sqlmodel.Field(default_factory=utcnow, index=True)


class AlertEventRead(AlertEventBase):
    model_config = SQLMODEL_READ_CONFIG

    id: int
    created_at: datetime.datetime


# Tables whose rows belong to one user (``user_id``); everything else is shared.
OWNED_TABLES = (
    "summarytemplaterow",
    "holding",
    "trade",
    "portfoliopolicyrow",
    "strategyrow",
    "strategytrialrow",
    "strategyincubationrow",
    "watchedinstrument",
    "alertrule",
    "alertevent",
)
