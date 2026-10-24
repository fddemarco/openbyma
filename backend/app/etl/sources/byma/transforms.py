"""Pure functions turning BYMA payloads into rows. No I/O, no dlt."""

import re
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

MARKET_TZ = ZoneInfo("America/Argentina/Buenos_Aires")

# Settlement code (what the quote API takes) <-> label (what history symbols use).
SETTLEMENTS = {"1": "CI", "2": "24HS", "3": "48HS"}
_SETTLEMENT_CODES = {label: code for code, label in SETTLEMENTS.items()}

INTRADAY_RESOLUTIONS = ("1", "5", "60")
RESOLUTIONS = (*INTRADAY_RESOLUTIONS, "D", "W", "M")


def parse_settlement(value: str) -> tuple[str, str]:
    """Accept ``"1"/"2"/"3"`` or ``"CI"/"24HS"/"48HS"``; return ``(code, label)``."""
    v = str(value).strip().upper()
    if v in SETTLEMENTS:
        return v, SETTLEMENTS[v]
    if v in _SETTLEMENT_CODES:
        return _SETTLEMENT_CODES[v], v
    raise ValueError(f"Unknown settlement {value!r}. Use CI/24HS/48HS or 1/2/3.")


def history_symbol(symbol: str, settlement: str) -> str:
    """``("GGAL", "24HS") -> "GGAL 24HS"``: the history endpoint wants the settlement."""
    return f"{symbol.strip().upper()} {parse_settlement(settlement)[1]}"


def to_trade_date(ts: datetime) -> date:
    return ts.astimezone(MARKET_TZ).date()


def market_today() -> date:
    return datetime.now(MARKET_TZ).date()


def is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def closed_day_reason(day: date) -> str:
    """Human explanation for an all-zero answer on ``day`` (market date)."""
    name = day.strftime("%A")
    if is_weekend(day):
        return f"{name} {day}: weekend, the market is closed"
    return f"{name} {day}: holiday, or the session has not started yet"


def is_zero_bar(row: dict[str, Any]) -> bool:
    """A bar with no information at all: OHLC and volume all zero.

    Not the same as a no-trade bar, where BYMA sets open/high/low and volume
    to 0 but carries the previous close forward; those are kept.
    """
    return not any(row.get(k) for k in ("open", "high", "low", "close", "volume"))


def history_to_rows(
    payload: dict[str, Any], symbol: str, settlement: str | None, resolution: str
) -> list[dict[str, Any]]:
    """Convert a TradingView-style ``{"s","t","o","h","l","c","v"}`` payload to bar rows."""
    status = payload.get("s")
    if status == "no_data":
        return []
    if status == "error":
        raise ValueError(f"BYMA history error for {symbol}: {payload.get('errmsg')}")
    if status != "ok":
        raise ValueError(f"Unexpected history status {status!r} for {symbol}")

    columns = {k: payload.get(k) or [] for k in "tohlcv"}
    lengths = {k: len(v) for k, v in columns.items()}
    if len(set(lengths.values())) != 1:
        raise ValueError(f"History arrays for {symbol} have unequal lengths: {lengths}")

    rows = []
    for t, o, h, low, c, v in zip(*columns.values(), strict=True):
        ts = datetime.fromtimestamp(int(t), UTC)
        rows.append(
            {
                "symbol": symbol,
                "settlement": settlement,
                "resolution": resolution,
                "ts_utc": ts,
                "trade_date": to_trade_date(ts),
                "open": float(o),
                "high": float(h),
                "low": float(low),
                "close": float(c),
                "volume": int(v),
            }
        )
    return rows


def is_daily_series(rows: list[dict[str, Any]]) -> bool:
    """True when every bar is stamped at midnight Buenos Aires (a daily bar)."""
    return all(r["ts_utc"].astimezone(MARKET_TZ).time() == time(0) for r in rows)


# API field -> column name for quote and panel rows. Unlisted fields are kept
# under their snake_cased API name.
FIELD_MAP = {
    "symbol": "symbol",
    "settlementType": "settlement",
    "openingPrice": "open",
    "tradingHighPrice": "high",
    "tradingLowPrice": "low",
    "settlementPrice": "last_price",
    "closingPrice": "close",
    "previousClosingPrice": "prev_close",
    "previousSettlementPrice": "prev_settlement_price",
    "imbalance": "pct_change",  # fraction: -0.0118 = -1.18 %
    "volume": "volume",  # nominal units
    "volumeAmount": "turnover",  # traded amount in denomination currency
    "numberOfOrders": "trades",
    "bidPrice": "bid",
    "quantityBid": "bid_size",
    "offerPrice": "ask",
    "quantityOffer": "ask_size",
    "tradeHour": "trade_time",
    "denominationCcy": "currency",
    "securityType": "security_type",
    "securitySubType": "security_sub_type",
    "market": "market",
}

FLOAT_COLUMNS = {
    "open",
    "high",
    "low",
    "last_price",
    "close",
    "prev_close",
    "prev_settlement_price",
    "pct_change",
    "turnover",
    "bid",
    "ask",
    "vwap",
    "trade",
}
INT_COLUMNS = {"volume", "trades", "bid_size", "ask_size", "trade_volume", "open_interest"}


def snake_case(name: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name)
    return re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(float(value))


def parse_trade_time(value: Any) -> time | None:
    """``"13:45"`` or ``"13:45:51"`` -> ``time``; empty -> ``None``."""
    if not value:
        return None
    return time.fromisoformat(str(value).strip())


def normalise_quote(raw: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for key, value in raw.items():
        col = FIELD_MAP.get(key) or snake_case(key)
        if col in FLOAT_COLUMNS:
            value = _to_float(value)
        elif col in INT_COLUMNS:
            value = _to_int(value)
        elif col == "trade_time":
            value = parse_trade_time(value)
        elif col == "settlement" and value not in (None, ""):
            value = parse_settlement(value)[1]
        row[col] = value
    return row


def has_trading(row: dict[str, Any]) -> bool:
    """False for the all-zero rows BYMA serves when nothing traded (e.g. weekends)."""
    return bool(row.get("last_price") or row.get("volume"))


# Panel rows and quotes share the same field set.
normalise_panel_row = normalise_quote
