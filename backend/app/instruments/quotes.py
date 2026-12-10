"""Latest prices, trend and indicator signal counts of one instrument, read through the
warehouse: BYMA daily candles (pesos) or Yahoo candles (dollars)."""

import statistics
from collections.abc import Sequence
from typing import Literal

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt

from app import models, warehouse

TABLES = {models.Market.byma: ("byma", "candles"), models.Market.us: ("yahoo", "candles")}
CURRENCIES = {models.Market.byma: "ARS", models.Market.us: "USD"}
SIGNALS = ("analytics", "indicators")
DOLLAR_RATES = ("marts", "dollar_rates")
SIGNAL_COLUMNS = ("signals_positive", "signals_neutral", "signals_negative")
SIGNAL_SETTLEMENT = "24HS"
SMA_SHORT = 50
SMA_LONG = 200
RISING_LAG = 20
HIGH_WINDOW = 250
HISTORY = HIGH_WINDOW + RISING_LAG
HORIZONS = (5, 21, 63, 252)
AVERAGE_DAYS = (10, 20, 50, 100, 150, 200)
VOLUME_WINDOW = 20

Trend = Literal["up", "down", "mixed"]


class Close(pydantic.BaseModel):
    trade_date: pendulum_dt.Date
    close: float
    volume: float | None = None


class MovingAverage(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    days: int
    value: float


class DollarRate(pydantic.BaseModel):
    """Pesos per dollar on one market date (``marts.dollar_rates``)."""

    model_config = models.READ_CONFIG

    trade_date: pendulum_dt.Date
    mep: float | None = None
    ccl: float | None = None


class SignalCounts(pydantic.BaseModel):
    signals_positive: int | None = None
    signals_neutral: int | None = None
    signals_negative: int | None = None


class HorizonReturn(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    days: int = pydantic.Field(description="Trading days back")
    value: float | None


class Snapshot(pydantic.BaseModel):
    """An instrument on its latest traded day."""

    model_config = models.READ_CONFIG

    symbol: str
    market: models.Market
    currency: str
    trade_date: pendulum_dt.Date
    close: float
    daily_return: float | None = None
    returns: list[HorizonReturn] = pydantic.Field(default_factory=list)
    trend: Trend | None = pydantic.Field(
        None, description="up: close above the 50-day average, above the 200-day; down: reverse"
    )
    above_long_average: bool | None = None
    long_average_rising: bool | None = pydantic.Field(
        None, description="200-day average higher than 20 trading days earlier"
    )
    from_high: float | None = pydantic.Field(None, description="Close / 250-day high - 1")
    signals_positive: int | None = None
    signals_neutral: int | None = None
    signals_negative: int | None = None
    volume_ratio: float | None = pydantic.Field(
        None, description="Latest volume / average volume of the 20 sessions before it"
    )
    moving_averages: list[MovingAverage] = pydantic.Field(
        default_factory=list, description="Simple averages of the closes, where history allows"
    )
    close_usd: float | None = pydantic.Field(
        None, description="A pesos close in dollars at the MEP rate of its day"
    )
    daily_return_usd: float | None = None
    returns_usd: list[HorizonReturn] = pydantic.Field(
        default_factory=list,
        description="Returns in dollars: each close divided by the MEP rate of its day",
    )


def trend_of(closes: Sequence[float]) -> Trend | None:
    """The summary's trend rule on closes ordered newest first."""
    if len(closes) < SMA_LONG:
        return None
    short = statistics.fmean(closes[:SMA_SHORT])
    long = statistics.fmean(closes[:SMA_LONG])
    if closes[0] > short > long:
        return "up"
    if closes[0] < short < long:
        return "down"
    return "mixed"


def growth(newest_first: Sequence[float], days: int) -> float | None:
    if len(newest_first) <= days or not newest_first[days]:
        return None
    return newest_first[0] / newest_first[days] - 1


def in_dollars(newest_first: Sequence[Close], rates: Sequence[DollarRate]) -> list[Close]:
    """Pesos closes divided by the MEP rate of their day, or of the latest day before it
    with a rate (a holiday on one side, or too few pairs). Closes older than the first
    rate are left out."""
    known = sorted((rate.trade_date, rate.mep) for rate in rates if rate.mep)
    converted: list[Close] = []
    index, latest = 0, None
    for row in reversed(newest_first):
        while index < len(known) and known[index][0] <= row.trade_date:
            latest = known[index][1]
            index += 1
        if latest is not None:
            converted.append(Close(trade_date=row.trade_date, close=row.close / latest))
    converted.reverse()
    return converted


def volume_ratio(newest_first: Sequence[Close]) -> float | None:
    """Latest volume over the average of the sessions before it that traded. No-trade bars
    (volume 0, the close carried over) would make any normal day look like a spike."""
    if len(newest_first) <= VOLUME_WINDOW or newest_first[0].volume is None:
        return None
    traded = [
        row.volume for row in newest_first[1 : VOLUME_WINDOW + 1] if row.volume and row.volume > 0
    ]
    if len(traded) < VOLUME_WINDOW // 2:
        return None
    return newest_first[0].volume / statistics.fmean(traded)


def moving_averages(closes: Sequence[float]) -> list[MovingAverage]:
    return [
        MovingAverage(days=days, value=statistics.fmean(closes[:days]))
        for days in AVERAGE_DAYS
        if len(closes) >= days
    ]


def horizon_returns(closes: Sequence[float]) -> list[HorizonReturn]:
    return [
        HorizonReturn(days=days, value=closes[0] / closes[days] - 1 if len(closes) > days else None)
        for days in HORIZONS
    ]


def snapshot_of(symbol: str, market: models.Market, newest_first: Sequence[Close]) -> Snapshot:
    closes = [row.close for row in newest_first]
    latest = newest_first[0]
    found = Snapshot(
        symbol=symbol,
        market=market,
        currency=CURRENCIES[market],
        trade_date=latest.trade_date,
        close=latest.close,
        trend=trend_of(closes),
        returns=horizon_returns(closes),
        volume_ratio=volume_ratio(newest_first),
        moving_averages=moving_averages(closes),
    )
    if len(closes) > 1 and closes[1]:
        found.daily_return = closes[0] / closes[1] - 1
    if len(closes) >= SMA_LONG:
        long_average = statistics.fmean(closes[:SMA_LONG])
        found.above_long_average = closes[0] > long_average
        if len(closes) >= SMA_LONG + RISING_LAG:
            earlier = statistics.fmean(closes[RISING_LAG : RISING_LAG + SMA_LONG])
            found.long_average_rising = long_average > earlier
    found.from_high = closes[0] / max(closes[:HIGH_WINDOW]) - 1
    return found


def with_dollars(found: Snapshot, dollars: Sequence[Close]) -> Snapshot:
    """``found`` with its dollar close and returns, when its latest close has a rate."""
    if not dollars or dollars[0].trade_date != found.trade_date:
        return found
    closes = [row.close for row in dollars]
    return found.model_copy(
        update={
            "close_usd": closes[0],
            "daily_return_usd": closes[0] / closes[1] - 1 if len(closes) > 1 else None,
            "returns_usd": horizon_returns(closes),
        }
    )


class Quotes:
    """Reads closes and signal counts; caches which tables and columns exist."""

    def __init__(self, store: warehouse.Warehouse) -> None:
        self.store = store
        self.present: dict[tuple[str, str], bool] = {}
        self.signal_columns: bool | None = None

    def has(self, table: tuple[str, str]) -> bool:
        if table not in self.present:
            self.present[table] = table[1] in self.store.tables(table[0])
        return self.present[table]

    def has_signals(self) -> bool:
        if self.signal_columns is None:
            self.signal_columns = self.has(SIGNALS) and set(SIGNAL_COLUMNS) <= set(
                self.store.frame(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = :table",
                    schema=SIGNALS[0],
                    table=SIGNALS[1],
                )["column_name"].to_list()
            )
        return self.signal_columns

    def closes(
        self,
        symbol: str,
        market: models.Market,
        since: pendulum.Date | None = None,
        limit: int = HISTORY,
    ) -> list[Close]:
        """Closes newest first: the last ``limit``, or all since ``since``."""
        table = TABLES[market]
        if not self.has(table):
            return []
        resolution = "resolution = 'D' AND " if market is models.Market.byma else ""
        since_filter = "AND trade_date >= :since " if since else ""
        params: dict[str, object] = {"symbol": symbol}
        if since:
            params["since"] = since
        else:
            params["limit"] = limit
        return self.store.rows(
            Close,
            f"SELECT trade_date, close, volume FROM {warehouse.quote(*table)} "
            f"WHERE {resolution}symbol = :symbol AND close > 0 {since_filter}"
            f"ORDER BY trade_date DESC{'' if since else ' LIMIT :limit'}",
            **params,
        )

    def signals(self, symbol: str) -> SignalCounts:
        if not self.has_signals():
            return SignalCounts()
        rows = self.store.rows(
            SignalCounts,
            f"SELECT {', '.join(SIGNAL_COLUMNS)} FROM {warehouse.quote(*SIGNALS)} "
            "WHERE symbol = :symbol AND settlement = :settlement "
            "ORDER BY trade_date DESC LIMIT 1",
            symbol=symbol,
            settlement=SIGNAL_SETTLEMENT,
        )
        return rows[0] if rows else SignalCounts()

    def snapshot(self, symbol: str, market: models.Market) -> Snapshot | None:
        rows = self.closes(symbol, market)
        if not rows:
            return None
        found = snapshot_of(symbol, market, rows)
        if market is models.Market.byma:
            found = found.model_copy(update=self.signals(symbol).model_dump())
            found = with_dollars(found, in_dollars(rows, self.dollar_rates(rows[-1].trade_date)))
        return found

    def dollar_rates(self, since: pendulum.Date | None = None) -> list[DollarRate]:
        """MEP and CCL rates oldest first, from a week before ``since`` (to carry one
        forward into the first days)."""
        if not self.has(DOLLAR_RATES):
            return []
        since_filter = "WHERE trade_date >= :since " if since else ""
        params: dict[str, object] = {"since": since.subtract(days=7)} if since else {}
        return self.store.rows(
            DollarRate,
            f"SELECT trade_date, mep, ccl FROM {warehouse.quote(*DOLLAR_RATES)} "
            f"{since_filter}ORDER BY trade_date",
            **params,
        )

    def latest_dollar_rate(self) -> DollarRate | None:
        if not self.has(DOLLAR_RATES):
            return None
        rows = self.store.rows(
            DollarRate,
            f"SELECT trade_date, mep, ccl FROM {warehouse.quote(*DOLLAR_RATES)} "
            "WHERE mep IS NOT NULL ORDER BY trade_date DESC LIMIT 1",
        )
        return rows[0] if rows else None
