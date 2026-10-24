from typing import Any

import pendulum
import pytest
from pydantic import ValidationError

from app.etl.sources.byma import (
    Candle,
    CandleBatch,
    HistoryPayload,
    MarketRow,
    PanelSnapshot,
    SearchMatch,
    Settlement,
    Ticker,
    snake_case,
)
from app.market import MarketCalendar
from tests.byma_fixtures import load

PANELS = ("leading-equity", "general-equity", "cedears", "etf")
MARKET = MarketCalendar()
GGAL = Ticker.of("GGAL", "24HS")


def _panel_rows(panel: str) -> list[dict[str, object]]:
    fixture = load(panel)
    return fixture["data"] if isinstance(fixture, dict) else fixture


def _candles(payload: dict[str, Any], ticker: Ticker = GGAL, resolution: str = "D") -> CandleBatch:
    return HistoryPayload.model_validate(payload).to_candles(ticker, resolution, MARKET)


def test_history_candles_from_fixture() -> None:
    batch = _candles(load("chart_historical-series_history"))
    assert len(batch.candles) == 5
    assert batch.candles[0] == Candle(
        symbol="GGAL",
        settlement=Settlement.T24,
        resolution="D",
        ts_utc=pendulum.datetime(2026, 9, 16, 3),
        trade_date=pendulum.date(2026, 9, 16),
        open=6705.0,
        high=6830.0,
        low=6660.0,
        close=6760.0,
        volume=1009667,
    )
    # Daily bars are stamped 03:00 UTC = midnight Buenos Aires, so the trade
    # date must come from the market timezone, not from UTC midnight math.
    assert all(c.ts_utc.hour == 3 for c in batch.candles)
    assert batch.candles[-1].trade_date == pendulum.date(2026, 9, 22)
    assert isinstance(batch.candles[0].ts_utc, pendulum.DateTime)
    assert isinstance(batch.candles[0].trade_date, pendulum.Date)
    assert batch.is_daily(MARKET)
    assert batch.useful() == batch.candles and batch.zero_days() == []


def test_index_candles_have_zero_volume_and_no_settlement_column() -> None:
    batch = _candles(load("chart_index-historical-series_history"), Ticker.of("M"))
    assert len(batch.candles) == 5 and all(c.volume == 0 for c in batch.candles)
    row = batch.candles[0].row()
    assert "settlement" not in row and row["symbol"] == "M"


def test_trade_date_uses_buenos_aires() -> None:
    # 2026-09-16 02:00 UTC is still 2026-09-15 in Buenos Aires (UTC-3).
    ts = int(pendulum.datetime(2026, 9, 16, 2).timestamp())
    payload = {"s": "ok", "t": [ts], "o": [1], "h": [1], "l": [1], "c": [1], "v": [1]}
    batch = _candles(payload, resolution="60")
    assert batch.candles[0].trade_date == pendulum.date(2026, 9, 15)
    assert not batch.is_daily(MARKET)


def test_empty_batch_is_not_daily() -> None:
    assert not CandleBatch().is_daily(MARKET)


def test_history_no_data_is_empty() -> None:
    assert _candles({"s": "no_data"}).candles == []


def test_history_error_raises_with_message() -> None:
    with pytest.raises(ValueError, match="bad symbol"):
        _candles({"s": "error", "errmsg": "bad symbol"})


def test_history_unequal_arrays_raise() -> None:
    payload = load("chart_historical-series_history")
    payload["v"] = payload["v"][:-1]
    with pytest.raises(ValueError, match="unequal lengths"):
        _candles(payload)


def test_history_unknown_status_raises() -> None:
    with pytest.raises(ValueError, match="Unexpected"):
        _candles({"s": "weird"})


def test_history_bad_types_fail_validation() -> None:
    with pytest.raises(ValidationError):
        HistoryPayload.model_validate({"s": "ok", "t": ["not a timestamp"]})


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", Settlement.CI),
        ("ci", Settlement.CI),
        ("2", Settlement.T24),
        ("24hs", Settlement.T24),
        (" 48HS ", Settlement.T48),
        (Settlement.T24, Settlement.T24),
    ],
)
def test_settlement_parse(value: str, expected: Settlement) -> None:
    assert Settlement.parse(value) is expected


def test_settlement_codes_and_unknown() -> None:
    assert [s.code() for s in Settlement] == ["1", "2", "3"]
    with pytest.raises(ValueError, match="Unknown settlement"):
        Settlement.parse("T+5")


def test_ticker_history_symbol() -> None:
    assert Ticker.of("ggal", "24HS").history_symbol() == "GGAL 24HS"
    assert Ticker.of("GGAL", "1").history_symbol() == "GGAL CI"
    assert Ticker.of("m").history_symbol() == "M"  # indices have no settlement


def test_market_row_from_quote_fixture() -> None:
    (raw,) = load("bnown_fichatecnica_especies_cotizacion")["data"]
    row = MarketRow.model_validate(raw)
    assert row.symbol == "GGAL"
    assert row.settlement is Settlement.T24
    assert row.last_price == 5830.0
    assert row.turnover == 5403022585.0
    assert row.trades == 2966
    assert row.volume == 921069
    assert row.pct_change == -0.0118
    assert (row.open, row.high, row.low) == (5910.0, 5945.0, 5815.0)
    assert row.trade_time == pendulum.time(13, 45, 51)
    assert row.currency == "ARS"
    assert row.trade_volume == 921069 and row.tick_direction == -1
    assert isinstance(row.vwap, float)
    assert row.has_trading()

    dumped = row.row()
    assert dumped["last_price"] == 5830.0 and dumped["settlement"] == "24HS"
    assert all(k == snake_case(k) for k in dumped)


def test_market_row_keeps_unknown_fields_snake_cased() -> None:
    row = MarketRow.model_validate({"symbol": "X", "brandNewField": 7, "otherThing_": "a"})
    assert row.row()["brand_new_field"] == 7
    assert row.row()["other_thing"] == "a"


def test_market_row_coercions() -> None:
    row = MarketRow.model_validate(
        {
            "symbol": "X",
            "settlementType": "1",
            "volume": 921069.0,  # BYMA sometimes sends integers as floats
            "numberOfOrders": "12",
            "settlementPrice": "10.5",
            "tradeHour": "13:45",
            "denominationCcy": "",  # empty string means "no value"
        }
    )
    assert row.settlement is Settlement.CI
    assert (row.volume, row.trades, row.last_price) == (921069, 12, 10.5)
    assert row.trade_time == pendulum.time(13, 45)
    assert row.currency is None
    assert MarketRow.model_validate({"symbol": "X", "tradeHour": ""}).trade_time is None


@pytest.mark.parametrize("panel", PANELS)
def test_market_rows_for_all_panels(panel: str) -> None:
    for raw in _panel_rows(panel):
        row = MarketRow.model_validate(raw)
        assert row.symbol and row.settlement in set(Settlement)
        assert isinstance(row.volume, int)
        assert isinstance(row.last_price, float)


def test_panel_snapshot_to_instrument() -> None:
    snapshot_time = pendulum.datetime(2026, 10, 22, 15)
    raw = _panel_rows("cedears")[1]
    snapshot = PanelSnapshot.model_validate(
        {**raw, "panel": "cedears", "snapshot_at": snapshot_time}
    )
    instrument = snapshot.instrument()
    assert instrument.symbol == snapshot.symbol
    assert (instrument.panel, instrument.currency) == ("cedears", "EXT")
    assert instrument.last_seen_at == snapshot_time
    assert {"symbol", "settlement", "panel", "currency", "market", "last_seen_at"} <= set(
        instrument.row()
    )


def test_search_result() -> None:
    hit = SearchMatch.model_validate(load("instruments-for-header-search")[0])
    assert (hit.symbol, hit.instrument_type, hit.maturity) == ("GGAL", "Accion", "24hs")


def test_snake_case() -> None:
    assert snake_case("previousSettlementPrice") == "previous_settlement_price"
    assert snake_case("oid_") == "oid"
    assert snake_case("T1") == "t1"
