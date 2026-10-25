"""Buy and sell targets per ticker, analysis date and horizon."""

import datetime
import enum

import pydantic

from app import models as app_models

DEFAULT_HORIZONS = (2, 4, 8, 16)


class Method(enum.StrEnum):
    volatility = "volatility"
    trend = "trend"
    atr = "atr"


class Band(pydantic.BaseModel):
    """The price a method expects after some bars, with the interval around it."""

    expected: float
    low: float
    high: float


class Target(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    horizon: int  # traded bars ahead
    target_date: datetime.date  # that many weekdays after the analysis date
    expected: float
    buy: float  # the interval's lower bound: a price worth buying at
    sell: float  # the interval's upper bound: a price worth selling at
    buy_pct: float  # buy and sell as fractions of the close
    sell_pct: float
    realized_close: float | None = None  # the close `horizon` traded bars later, when known
    realized_date: datetime.date | None = None
    within: bool | None = None  # whether the realized close stayed inside the interval


class TargetSet(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    symbol: str
    settlement: str
    as_of: datetime.date
    close: float
    method: Method
    confidence: float
    daily_volatility: float | None  # the daily sigma the bands use
    volatility_source: str | None  # the indicator column it came from
    targets: list[Target]
