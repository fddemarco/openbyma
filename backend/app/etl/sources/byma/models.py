"""Typed models for BYMA payloads and the rows loaded into DuckDB.

API field names map to column names through aliases; validation does the
coercion (``"5830"`` -> ``5830.0``, ``"13:45"`` -> ``time``, ``"2"`` -> ``24HS``).
Rows become dicts only at the dlt boundary (``.row()``).
"""

import datetime
import re
from typing import Any, Literal

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt

from app import market as app_market
from app.etl.sources.byma import settlement as settlements


def snake_case(name: str) -> str:
    """``previousSettlementPrice`` -> ``previous_settlement_price``."""
    separated = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name)
    return re.sub(r"[^0-9a-zA-Z]+", "_", separated).strip("_").lower()


class Candle(pydantic.BaseModel):
    """One OHLCV bar; ``settlement`` is ``None`` for indices."""

    symbol: str
    settlement: settlements.Settlement | None
    resolution: str
    ts_utc: pendulum_dt.DateTime
    trade_date: pendulum_dt.Date  # market date
    open: float
    high: float
    low: float
    close: float
    volume: int

    def is_zero(self) -> bool:
        """No information at all: OHLC and volume all zero.

        Not the same as a no-trade bar, where BYMA sets open/high/low and volume
        to 0 but carries the previous close forward; those are kept.
        """
        return not any((self.open, self.high, self.low, self.close, self.volume))

    def row(self) -> dict[str, Any]:
        # Index candles have no settlement column (and a key without it).
        return self.model_dump(exclude={"settlement"} if self.settlement is None else set())


class CandleBatch(pydantic.BaseModel):
    """Candles from one history response, with the checks the loader needs."""

    candles: list[Candle] = pydantic.Field(default_factory=list)

    def is_daily(self, market: app_market.MarketClock) -> bool:
        """Every bar stamped at market midnight: daily bars, whatever was requested."""
        return bool(self.candles) and all(market.is_midnight(c.ts_utc) for c in self.candles)

    def useful(self) -> list[Candle]:
        return [c for c in self.candles if not c.is_zero()]

    def zero_candles(self, after: pendulum_dt.DateTime | None = None) -> list[Candle]:
        """All-zero bars, only those stamped after ``after`` when given."""
        return [c for c in self.candles if c.is_zero() and (after is None or c.ts_utc > after)]

    def zero_days(self, after: pendulum_dt.DateTime | None = None) -> list[pendulum_dt.Date]:
        return [c.trade_date for c in self.zero_candles(after)]

    def weekend_days(self) -> list[pendulum_dt.Date]:
        """Bars *with data* dated on a weekend (never seen; would mean the API changed)."""
        return [c.trade_date for c in self.useful() if app_market.is_weekend(c.trade_date)]


class HistoryPayload(pydantic.BaseModel):
    """TradingView-style series from the history endpoints."""

    status: Literal["ok", "no_data", "error"] | str = pydantic.Field(alias="s")
    error_message: str | None = pydantic.Field(None, alias="errmsg")
    timestamps: list[int] = pydantic.Field(default_factory=list, alias="t")
    opens: list[float] = pydantic.Field(default_factory=list, alias="o")
    highs: list[float] = pydantic.Field(default_factory=list, alias="h")
    lows: list[float] = pydantic.Field(default_factory=list, alias="l")
    closes: list[float] = pydantic.Field(default_factory=list, alias="c")
    volumes: list[float] = pydantic.Field(default_factory=list, alias="v")

    def to_candles(
        self, ticker: settlements.Ticker, resolution: str, market: app_market.MarketClock
    ) -> CandleBatch:
        """Validate the status and array lengths, then build one candle per bar."""
        symbol = ticker.history_symbol()
        if self.status == "no_data":
            return CandleBatch()
        if self.status == "error":
            raise ValueError(f"BYMA history error for {symbol}: {self.error_message}")
        if self.status != "ok":
            raise ValueError(f"Unexpected history status {self.status!r} for {symbol}")
        series = [self.timestamps, self.opens, self.highs, self.lows, self.closes, self.volumes]
        lengths = dict(zip("tohlcv", map(len, series), strict=True))
        if len(set(lengths.values())) != 1:
            raise ValueError(f"History arrays for {symbol} have unequal lengths: {lengths}")
        candles = []
        for t, o, h, low, c, v in zip(*series, strict=True):
            timestamp = pendulum.from_timestamp(int(t))
            candles.append(
                Candle(
                    symbol=ticker.symbol,
                    settlement=ticker.settlement,
                    resolution=resolution,
                    ts_utc=timestamp,
                    trade_date=market.trade_date(timestamp),
                    open=o,
                    high=h,
                    low=low,
                    close=c,
                    volume=int(v),
                )
            )
        return CandleBatch(candles=candles)


class MarketRow(pydantic.BaseModel):
    """A quote or panel row (same field set). Unknown API fields are kept, snake_cased."""

    model_config = pydantic.ConfigDict(extra="allow", populate_by_name=True)

    symbol: str
    settlement: settlements.Settlement | None = pydantic.Field(None, alias="settlementType")
    open: float | None = pydantic.Field(None, alias="openingPrice")
    high: float | None = pydantic.Field(None, alias="tradingHighPrice")
    low: float | None = pydantic.Field(None, alias="tradingLowPrice")
    last_price: float | None = pydantic.Field(None, alias="settlementPrice")
    close: float | None = pydantic.Field(None, alias="closingPrice")
    prev_close: float | None = pydantic.Field(None, alias="previousClosingPrice")
    prev_settlement_price: float | None = pydantic.Field(None, alias="previousSettlementPrice")
    # A fraction: -0.0118 = -1.18 %.
    pct_change: float | None = pydantic.Field(None, alias="imbalance")
    volume: int | None = None  # nominal units
    turnover: float | None = pydantic.Field(None, alias="volumeAmount")  # in denomination currency
    trades: int | None = pydantic.Field(None, alias="numberOfOrders")
    bid: float | None = pydantic.Field(None, alias="bidPrice")
    bid_size: int | None = pydantic.Field(None, alias="quantityBid")
    ask: float | None = pydantic.Field(None, alias="offerPrice")
    ask_size: int | None = pydantic.Field(None, alias="quantityOffer")
    # No pendulum pydantic type for a bare time of day; stdlib `time` it is.
    trade_time: datetime.time | None = pydantic.Field(None, alias="tradeHour")
    currency: str | None = pydantic.Field(None, alias="denominationCcy")
    security_type: str | None = pydantic.Field(None, alias="securityType")
    security_sub_type: str | None = pydantic.Field(None, alias="securitySubType")
    market: str | None = None
    vwap: float | None = None
    trade: float | None = None
    trade_volume: int | None = pydantic.Field(None, alias="tradeVolume")
    open_interest: int | None = pydantic.Field(None, alias="openInterest")
    tick_direction: int | None = pydantic.Field(None, alias="tickDirection")
    description: str | None = None
    security_desc: str | None = pydantic.Field(None, alias="securityDesc")

    @pydantic.model_validator(mode="before")
    @classmethod
    def _normalise_keys(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        known = {f.alias or name for name, f in cls.model_fields.items()} | set(cls.model_fields)
        # "" means "no value"; unknown keys keep their (snake_cased) API name.
        return {
            (k if k in known else snake_case(k)): (None if v == "" else v) for k, v in data.items()
        }

    @pydantic.field_validator("settlement", mode="before")
    @classmethod
    def _settlement(cls, value: Any) -> settlements.Settlement | None:
        return None if value is None else settlements.Settlement.parse(str(value))

    @pydantic.field_validator(
        "volume", "trades", "bid_size", "ask_size", "trade_volume", "open_interest", mode="before"
    )
    @classmethod
    def _int_from_float(cls, value: Any) -> Any:
        # BYMA sends 921069 or 921069.0 depending on the day; both are integers.
        return int(float(value)) if isinstance(value, float | str) else value

    def has_trading(self) -> bool:
        """False for the all-zero rows BYMA serves when nothing traded (e.g. weekends)."""
        return bool(self.last_price or self.volume)

    def row(self) -> dict[str, Any]:
        # dlt warns about (and can't type) columns that only ever receive nulls.
        return self.model_dump(exclude_none=True)

    def instrument(self, panel: str, seen_at: pendulum.DateTime) -> "Instrument":
        return Instrument(
            symbol=self.symbol,
            settlement=self.settlement,
            panel=panel,
            security_type=self.security_type,
            security_sub_type=self.security_sub_type,
            currency=self.currency,
            market=self.market,
            last_seen_at=seen_at,
        )


class Instrument(pydantic.BaseModel):
    """A ticker seen in a panel (``instruments`` table, merged on symbol + settlement)."""

    symbol: str
    settlement: settlements.Settlement | None
    panel: str
    security_type: str | None
    security_sub_type: str | None
    currency: str | None
    market: str | None
    last_seen_at: pendulum_dt.DateTime

    def row(self) -> dict[str, Any]:
        # dlt warns about (and can't type) columns that only ever receive nulls.
        return self.model_dump(exclude_none=True)


class SearchMatch(pydantic.BaseModel):
    """A hit from the instrument search endpoint."""

    model_config = pydantic.ConfigDict(extra="allow")

    symbol: str
    description: str | None = None
    instrument_type: str | None = pydantic.Field(None, alias="type")
    market: str | None = None
    presentation: str | None = None
    maturity: str | None = pydantic.Field(None, alias="vencimiento")


class SecurityProfile(pydantic.BaseModel):
    """``bnown/fichatecnica/especies/general``: what a ticker is. For a CEDEAR,
    ``market_symbol`` is the underlying's ticker on ``origin_market`` (``BRK/B``)."""

    model_config = pydantic.ConfigDict(extra="allow", populate_by_name=True)

    isin: str | None = pydantic.Field(None, alias="codigoIsin")
    kind: str | None = pydantic.Field(None, alias="tipoEspecie")
    name: str | None = pydantic.Field(None, alias="denominacion")
    market_symbol: str | None = pydantic.Field(None, alias="simboloMercado")
    origin_market: str | None = pydantic.Field(None, alias="mercadoOrigen")
    issuer: str | None = pydantic.Field(None, alias="emisor")
