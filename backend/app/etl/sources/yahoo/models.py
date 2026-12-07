"""Yahoo Finance payloads, validated into typed rows.

yfinance returns pandas frames and loose dicts; the client turns them into
these models right away, so nothing else sees pandas or NaN.
"""

import datetime
import math
from typing import Any

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt


def finite(value: object) -> float | None:
    """A float, or ``None`` for missing, NaN and infinite values (pandas uses NaN for gaps)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
        return number if math.isfinite(number) else None
    return None


class YahooRow(pydantic.BaseModel):
    """Base for rows handed to dlt: NaN becomes null, and nulls are dropped."""

    model_config = pydantic.ConfigDict(populate_by_name=True)

    def row(self) -> dict[str, Any]:
        # dlt warns about (and can't type) columns that only ever receive nulls.
        return self.model_dump(exclude_none=True)


class ScreenedQuote(YahooRow):
    """A row from the Yahoo equity screener."""

    symbol: str
    name: str | None = pydantic.Field(None, alias="longName")
    short_name: str | None = pydantic.Field(None, alias="shortName")
    quote_type: str | None = pydantic.Field(None, alias="quoteType")
    exchange: str | None = None
    currency: str | None = None
    price: float | None = pydantic.Field(None, alias="regularMarketPrice")
    average_volume: float | None = pydantic.Field(None, alias="averageDailyVolume3Month")
    market_cap: float | None = pydantic.Field(None, alias="marketCap")

    @pydantic.field_validator("price", "average_volume", "market_cap", mode="before")
    @classmethod
    def drop_nan(cls, value: object) -> float | None:
        return finite(value)

    def dollar_volume(self) -> float:
        """Average traded value per day in USD (3-month average shares x last price)."""
        return (self.average_volume or 0) * (self.price or 0)


class Instrument(YahooRow):
    """A ticker in the universe and why it is there (``instruments`` table)."""

    symbol: str
    name: str | None = None
    quote_type: str | None = None
    exchange: str | None = None
    currency: str | None = None
    dollar_volume: float | None = None
    reasons: str
    last_seen_at: pendulum_dt.DateTime


class Candle(YahooRow):
    """A daily bar (``candles`` table). Prices are as traded; ``adj_close`` is
    adjusted for splits and dividends."""

    symbol: str
    trade_date: pendulum_dt.Date
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    adj_close: float | None = None
    volume: int | None = None

    @classmethod
    def from_record(cls, symbol: str, record: dict[str, Any]) -> "Candle | None":
        """One record of ``yf.download(...)[symbol].reset_index()``; ``None`` for a gap."""
        close = finite(record.get("Close"))
        day = record.get("Date")
        if close is None or not isinstance(day, datetime.date):
            return None
        volume = finite(record.get("Volume"))
        return cls(
            symbol=symbol,
            trade_date=pendulum.date(day.year, day.month, day.day),
            open=finite(record.get("Open")),
            high=finite(record.get("High")),
            low=finite(record.get("Low")),
            close=close,
            adj_close=finite(record.get("Adj Close")),
            volume=int(volume) if volume is not None else None,
        )


FUNDAMENTAL_FIELDS = {
    "name": "longName",
    "quote_type": "quoteType",
    "sector": "sector",
    "industry": "industry",
    "currency": "financialCurrency",
}

FUNDAMENTAL_METRICS = {
    "market_cap": "marketCap",
    "enterprise_value": "enterpriseValue",
    "trailing_pe": "trailingPE",
    "forward_pe": "forwardPE",
    "peg_ratio": "trailingPegRatio",
    "price_to_book": "priceToBook",
    "price_to_sales": "priceToSalesTrailing12Months",
    "enterprise_to_ebitda": "enterpriseToEbitda",
    "total_revenue": "totalRevenue",
    "revenue_growth": "revenueGrowth",
    "earnings_growth": "earningsGrowth",
    "gross_margin": "grossMargins",
    "operating_margin": "operatingMargins",
    "profit_margin": "profitMargins",
    "return_on_equity": "returnOnEquity",
    "return_on_assets": "returnOnAssets",
    "debt_to_equity": "debtToEquity",
    "current_ratio": "currentRatio",
    "free_cash_flow": "freeCashflow",
    "dividend_yield": "dividendYield",
    "payout_ratio": "payoutRatio",
    "beta": "beta",
    "trailing_eps": "trailingEps",
    "forward_eps": "forwardEps",
    "book_value": "bookValue",
    "analyst_target_price": "targetMeanPrice",
    "analyst_recommendation": "recommendationMean",
    "analyst_count": "numberOfAnalystOpinions",
    "shares_outstanding": "sharesOutstanding",
    "total_assets": "totalAssets",
    "expense_ratio": "netExpenseRatio",
}


class Fundamentals(YahooRow):
    """A snapshot of one ticker's Yahoo profile and ratios on ``as_of`` (``fundamentals``)."""

    symbol: str
    as_of: pendulum_dt.Date
    name: str | None = None
    quote_type: str | None = None
    sector: str | None = None
    industry: str | None = None
    currency: str | None = None
    market_cap: float | None = None
    enterprise_value: float | None = None
    trailing_pe: float | None = None
    forward_pe: float | None = None
    peg_ratio: float | None = None
    price_to_book: float | None = None
    price_to_sales: float | None = None
    enterprise_to_ebitda: float | None = None
    total_revenue: float | None = None
    revenue_growth: float | None = None
    earnings_growth: float | None = None
    gross_margin: float | None = None
    operating_margin: float | None = None
    profit_margin: float | None = None
    return_on_equity: float | None = None
    return_on_assets: float | None = None
    debt_to_equity: float | None = None
    current_ratio: float | None = None
    free_cash_flow: float | None = None
    dividend_yield: float | None = None
    payout_ratio: float | None = None
    beta: float | None = None
    trailing_eps: float | None = None
    forward_eps: float | None = None
    book_value: float | None = None
    analyst_target_price: float | None = None
    analyst_recommendation: float | None = None
    analyst_count: float | None = None
    shares_outstanding: float | None = None
    total_assets: float | None = None
    expense_ratio: float | None = None

    @classmethod
    def from_info(cls, symbol: str, as_of: pendulum.Date, info: dict[str, Any]) -> "Fundamentals":
        """From ``yf.Ticker(symbol).get_info()``."""
        texts = {
            field: info[key]
            for field, key in FUNDAMENTAL_FIELDS.items()
            if isinstance(info.get(key), str)
        }
        metrics = {field: finite(info.get(key)) for field, key in FUNDAMENTAL_METRICS.items()}
        return cls.model_validate({"symbol": symbol, "as_of": as_of, **texts, **metrics})


class EarningsEvent(YahooRow):
    """A past or scheduled earnings release (``earnings``). ``surprise_pct`` is in percent."""

    symbol: str
    earnings_at: pendulum_dt.DateTime
    eps_estimate: float | None = None
    eps_reported: float | None = None
    surprise_pct: float | None = None

    @classmethod
    def from_record(cls, symbol: str, record: dict[str, Any]) -> "EarningsEvent | None":
        """One record of ``get_earnings_dates().reset_index()``."""
        moment = record.get("Earnings Date")
        if not isinstance(moment, datetime.datetime):
            return None
        return cls(
            symbol=symbol,
            earnings_at=pendulum.instance(moment).in_tz("UTC"),
            eps_estimate=finite(record.get("EPS Estimate")),
            eps_reported=finite(record.get("Reported EPS")),
            surprise_pct=finite(record.get("Surprise(%)")),
        )
