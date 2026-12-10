import datetime
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import dlt
import duckdb
import pendulum
import polars as pl
import pytest

from app import market, warehouse
from app.etl.sources import yahoo
from tests.yahoo_fixtures import TODAY, FakeYahoo, quote

CLOCK = market.MarketCalendar(market.NEW_YORK, clock=lambda: pendulum.datetime(2026, 10, 23, 22))


def make_source(fake: FakeYahoo, **options: Any) -> Any:
    settings: dict[str, Any] = {
        "top": 2,
        "etfs": ["SPY"],
        "years": 1,
        "api": fake,
        "underlyings": lambda: ["BRK.B"],
        "local_stocks": lambda: [],
        "clock": CLOCK,
        "delay": 0,
    }
    return yahoo.yahoo_market_source(**(settings | options))


def run(tmp_path: Path, source: Any) -> dlt.Pipeline:
    pipeline = dlt.pipeline(
        pipeline_name="yahoo_test",
        destination=dlt.destinations.duckdb(str(tmp_path / "w.duckdb")),
        dataset_name="yahoo",
        pipelines_dir=str(tmp_path / "dlt"),
    )
    pipeline.run(source)
    return pipeline


def query(tmp_path: Path, sql: str) -> list[tuple[Any, ...]]:
    with duckdb.connect(str(tmp_path / "w.duckdb"), read_only=True) as connection:
        return connection.execute(sql).fetchall()


class FakeEngine:
    """An in-memory DuckDB with a ``byma.instruments`` table."""

    dialect = "duckdb"

    def __init__(self) -> None:
        self.connection = duckdb.connect()
        self.connection.execute("CREATE SCHEMA byma")
        self.connection.execute(
            "CREATE TABLE byma.instruments "
            "(symbol TEXT, settlement TEXT, panel TEXT, currency TEXT)"
        )
        self.connection.execute(
            """
            INSERT INTO byma.instruments VALUES
              ('GGAL', '24HS', 'leading-equity', 'ARS'), ('GGAL', 'CI', 'leading-equity', 'ARS'),
              ('GGALD', '24HS', 'leading-equity', 'USD'), ('BMA', '24HS', 'general-equity', 'ARS'),
              ('AAPL', '24HS', 'cedears', 'ARS')
            """
        )

    def fetch(self, sql: str, params: Mapping[str, object]) -> pl.DataFrame:
        return self.connection.sql(sql, params=dict(params)).pl()


QUOTES = [quote("AAPL", 200, 50e6), quote("PENNY", 1, 300e6), quote("MSFT", 400, 20e6)]


def test_universe_ranks_by_traded_value_and_adds_etfs_and_cedears() -> None:
    screened = [yahoo.ScreenedQuote.model_validate(q) for q in QUOTES]
    members = yahoo.build_universe(screened, 2, ["SPY", "aapl"], ["BRK.B"], ["NVDA"])
    assert [(m.symbol, m.reasons) for m in members] == [
        ("AAPL", ["most-traded", "etf"]),
        ("MSFT", ["most-traded"]),
        ("SPY", ["etf"]),
        ("BRK-B", ["cedear"]),
        ("NVDA", ["requested"]),
    ]
    assert not members[0].is_etf()
    assert members[2].is_etf()


def test_load_writes_candles_universe_fundamentals_and_earnings(tmp_path: Path) -> None:
    fake = FakeYahoo(QUOTES)
    run(tmp_path, make_source(fake))
    instruments = query(tmp_path, "select symbol, reasons from yahoo.instruments order by symbol")
    assert instruments == [
        ("AAPL", "most-traded"),
        ("BRK-B", "cedear"),
        ("MSFT", "most-traded"),
        ("SPY", "etf"),
    ]
    first, last, symbols = query(
        tmp_path,
        "select min(trade_date), max(trade_date), count(distinct symbol) from yahoo.candles",
    )[0]
    assert (first, last, symbols) == (datetime.date(2025, 10, 23), datetime.date(2026, 10, 23), 4)
    assert query(tmp_path, "select count(*) from yahoo.fundamentals")[0][0] == 4
    # ETFs have no earnings.
    assert sorted(fake.earnings_calls) == ["AAPL", "BRK-B", "MSFT"]
    assert query(tmp_path, "select surprise_pct from yahoo.earnings limit 1") == [(10.0,)]


def test_local_stocks_get_fundamentals_but_no_yahoo_candles(tmp_path: Path) -> None:
    fake = FakeYahoo(QUOTES)
    run(tmp_path, make_source(fake, local_stocks=lambda: ["GGAL.BA"], earnings=False))
    assert "GGAL.BA" in fake.fundamental_calls
    assert query(tmp_path, "select name from yahoo.fundamentals where symbol = 'GGAL.BA'") == [
        ("GGAL.BA Inc.",)
    ]
    assert query(tmp_path, "select count(*) from yahoo.candles where symbol = 'GGAL.BA'") == [(0,)]
    fake.fundamental_calls.clear()
    run(tmp_path, make_source(fake, local_stocks=lambda: ["GGAL.BA"], local_fundamentals=False))
    assert fake.fundamental_calls == []


def test_local_stocks_are_the_peso_lines_of_the_equity_panels() -> None:
    store = warehouse.SQLWarehouse(FakeEngine())
    assert yahoo.byma_local_stocks(store) == ["BMA.BA", "GGAL.BA"]


def test_rerun_resumes_from_the_cursor_and_skips_fresh_snapshots(tmp_path: Path) -> None:
    fake = FakeYahoo(QUOTES)
    run(tmp_path, make_source(fake))
    rows = query(tmp_path, "select count(*) from yahoo.candles")[0][0]
    fake.history_calls.clear()
    fake.fundamental_calls.clear()
    run(tmp_path, make_source(fake))
    assert [start for start, _ in fake.history_calls] == [TODAY.subtract(days=5)]
    assert fake.fundamental_calls == []
    assert query(tmp_path, "select count(*) from yahoo.candles")[0][0] == rows


def test_missing_and_failed_tickers_are_reported_as_incomplete(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeYahoo(QUOTES)
    fake.empty = {"MSFT"}
    run(tmp_path, make_source(fake, batch_size=1, fundamentals=False, earnings=False))
    fake.failing = {"SPY"}
    caplog.clear()
    run(tmp_path, make_source(fake, batch_size=1, fundamentals=False, earnings=False))
    messages = {r.getMessage(): getattr(r, "incomplete", False) for r in caplog.records}
    assert messages["Yahoo candles: 1 ticker(s) not loaded (no data returned): MSFT"]
    assert messages["Yahoo candles: 1 ticker(s) not loaded (request failed): SPY"]


def test_time_budget_stops_the_run_and_the_next_run_continues(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeYahoo(QUOTES)
    ticks = iter(range(100))
    # Each budget check advances one minute; the budget is two minutes.
    source = make_source(
        fake,
        batch_size=1,
        budget_minutes=2,
        budget_clock=lambda: next(ticks) * 60.0,
        fundamentals=False,
        earnings=False,
    )
    run(tmp_path, source)
    loaded = {row[0] for row in query(tmp_path, "select distinct symbol from yahoo.candles")}
    assert loaded == {"AAPL"}
    assert any(
        "time budget used up" in r.getMessage() and getattr(r, "incomplete", False)
        for r in caplog.records
    )
    run(tmp_path, make_source(fake, fundamentals=False, earnings=False))
    loaded = {row[0] for row in query(tmp_path, "select distinct symbol from yahoo.candles")}
    assert loaded == {"AAPL", "MSFT", "SPY", "BRK-B"}


def test_candle_record_skips_gaps_and_nan() -> None:
    day = datetime.datetime(2026, 10, 23)
    assert yahoo.Candle.from_record("AAPL", {"Date": day, "Close": math.nan}) is None
    candle = yahoo.Candle.from_record(
        "AAPL", {"Date": day, "Open": 1.0, "Close": 2.0, "Adj Close": math.nan, "Volume": 10.0}
    )
    assert candle is not None
    assert candle.row() == {
        "symbol": "AAPL",
        "trade_date": pendulum.date(2026, 10, 23),
        "open": 1.0,
        "close": 2.0,
        "volume": 10,
    }


def test_fundamentals_keep_known_fields_only() -> None:
    info = {"longName": "Apple Inc.", "trailingPE": math.inf, "forwardPE": 28, "junk": [1]}
    row = yahoo.Fundamentals.from_info("AAPL", TODAY, info).row()
    assert row == {"symbol": "AAPL", "as_of": TODAY, "name": "Apple Inc.", "forward_pe": 28.0}


def test_earnings_record_converts_to_utc() -> None:
    moment = datetime.datetime(
        2026, 10, 30, 16, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=-4))
    )
    event = yahoo.EarningsEvent.from_record("AAPL", {"Earnings Date": moment, "EPS Estimate": 1.5})
    assert event is not None
    assert event.earnings_at == pendulum.datetime(2026, 10, 30, 20, 30)
    assert event.eps_reported is None
