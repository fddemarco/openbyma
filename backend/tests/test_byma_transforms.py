from datetime import UTC, date, datetime, time

import pytest

from app.etl.sources.byma.transforms import (
    history_symbol,
    history_to_rows,
    normalise_panel_row,
    normalise_quote,
    parse_settlement,
    parse_trade_time,
    snake_case,
)
from tests.byma_fixtures import load


def test_history_rows_from_fixture():
    rows = history_to_rows(load("chart_historical-series_history"), "GGAL", "24HS", "D")
    assert len(rows) == 5
    first = rows[0]
    assert first == {
        "symbol": "GGAL",
        "settlement": "24HS",
        "resolution": "D",
        "ts_utc": datetime(2026, 9, 16, 3, 0, tzinfo=UTC),
        "trade_date": date(2026, 9, 16),
        "open": 6705.0,
        "high": 6830.0,
        "low": 6660.0,
        "close": 6760.0,
        "volume": 1009667,
    }
    assert isinstance(first["volume"], int)
    # Daily bars are stamped 03:00 UTC = midnight Buenos Aires, so the trade
    # date must come from the market timezone, not from UTC midnight math.
    assert all(r["ts_utc"].hour == 3 for r in rows)
    assert [r["trade_date"].isoformat() for r in rows][-1] == "2026-09-22"


def test_index_history_has_zero_volume():
    rows = history_to_rows(load("chart_index-historical-series_history"), "M", None, "D")
    assert len(rows) == 5 and all(r["volume"] == 0 for r in rows)


def test_trade_date_uses_buenos_aires():
    # 2026-09-16 02:00 UTC is still 2026-09-15 in Buenos Aires (UTC-3).
    payload = {"s": "ok", "t": [1789524000], "o": [1], "h": [1], "l": [1], "c": [1], "v": [1]}
    (row,) = history_to_rows(payload, "X", "24HS", "60")
    assert row["trade_date"] == date(2026, 9, 15)


def test_history_no_data_is_empty():
    assert history_to_rows({"s": "no_data"}, "GGAL", "24HS", "D") == []


def test_history_error_raises_with_message():
    with pytest.raises(ValueError, match="bad symbol"):
        history_to_rows({"s": "error", "errmsg": "bad symbol"}, "X", "24HS", "D")


def test_history_unequal_arrays_raise():
    payload = load("chart_historical-series_history")
    payload["v"] = payload["v"][:-1]
    with pytest.raises(ValueError, match="unequal lengths"):
        history_to_rows(payload, "GGAL", "24HS", "D")


def test_history_unknown_status_raises():
    with pytest.raises(ValueError, match="Unexpected"):
        history_to_rows({"s": "weird"}, "GGAL", "24HS", "D")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", ("1", "CI")), ("ci", ("1", "CI")), ("2", ("2", "24HS")), ("24hs", ("2", "24HS"))],
)
def test_parse_settlement(value, expected):
    assert parse_settlement(value) == expected
    assert parse_settlement("48HS") == ("3", "48HS")


def test_parse_settlement_rejects_unknown():
    with pytest.raises(ValueError):
        parse_settlement("T+5")


def test_history_symbol():
    assert history_symbol("ggal", "24HS") == "GGAL 24HS"
    assert history_symbol("GGAL", "1") == "GGAL CI"


def test_normalise_quote_fixture():
    (raw,) = load("bnown_fichatecnica_especies_cotizacion")["data"]
    row = normalise_quote(raw)
    assert row["symbol"] == "GGAL"
    assert row["settlement"] == "24HS"
    assert row["last_price"] == 5830.0
    assert row["turnover"] == 5403022585.0
    assert row["trades"] == 2966
    assert row["volume"] == 921069
    assert row["pct_change"] == -0.0118
    assert row["open"] == 5910.0 and row["high"] == 5945.0 and row["low"] == 5815.0
    assert row["trade_time"] == time(13, 45, 51)
    assert row["currency"] == "ARS"
    # Unmapped fields are kept, snake_cased.
    assert row["trade_volume"] == 921069
    assert row["tick_direction"] == -1
    assert isinstance(row["vwap"], float)
    assert all(k == snake_case(k) for k in row)


def test_normalise_panel_rows_all_panels():
    for panel in ("leading-equity", "general-equity", "cedears", "etf"):
        fixture = load(panel)
        rows = fixture["data"] if isinstance(fixture, dict) else fixture
        for raw in rows:
            row = normalise_panel_row(raw)
            assert row["symbol"] and row["settlement"] in {"CI", "24HS", "48HS"}
            assert isinstance(row["volume"], int)
            assert isinstance(row["last_price"], float)


def test_parse_trade_time_formats():
    assert parse_trade_time("13:45") == time(13, 45)
    assert parse_trade_time("13:45:51") == time(13, 45, 51)
    assert parse_trade_time("") is None
    assert parse_trade_time(None) is None


def test_snake_case():
    assert snake_case("previousSettlementPrice") == "previous_settlement_price"
    assert snake_case("oid_") == "oid"
    assert snake_case("T1") == "t1"
