"""All-zero data from BYMA (weekends, holidays, untraded instruments): filters + warnings."""

import logging
from datetime import UTC, date, datetime

import dlt
import duckdb
import pytest
import responses

from app.etl.sources.byma import byma_candles_source, byma_snapshots_source
from app.etl.sources.byma import endpoints as ep
from app.etl.sources.byma import source as byma_source
from app.etl.sources.byma.source import format_days
from app.etl.sources.byma.transforms import (
    closed_day_reason,
    has_trading,
    is_weekend,
    is_zero_bar,
)
from tests.byma_fixtures import PREFIX, FakeByma, fixture_name, load

SATURDAY = date(2026, 10, 24)
MONDAY = date(2026, 10, 12)
# DAILY fixture bars: Wed 09-16, Thu 09-17, Fri 09-18, Mon 09-21, Tue 09-22 (03:00 UTC).
SAT_0919 = int(datetime(2026, 9, 19, 3, tzinfo=UTC).timestamp())
SUN_0920 = int(datetime(2026, 9, 20, 3, tzinfo=UTC).timestamp())


@pytest.fixture
def rsps():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as r:
        yield r


@pytest.fixture
def warnings(caplog):
    caplog.set_level(logging.INFO, logger="app")

    def get() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]

    return get


@pytest.fixture
def run(tmp_path):
    db = tmp_path / "w.duckdb"

    def run_source(source):
        dlt.pipeline(
            pipeline_name="zero",
            destination=dlt.destinations.duckdb(str(db)),
            dataset_name="byma",
            pipelines_dir=str(tmp_path / "dlt"),
        ).run(source)

    return run_source


def query(tmp_path, sql: str):
    with duckdb.connect(str(tmp_path / "w.duckdb"), read_only=True) as con:
        return con.execute(sql).fetchall()


def tables(tmp_path) -> set[str]:
    return {t for (t,) in query(tmp_path, "select table_name from duckdb_tables()")}


def candles(**kw):
    return byma_candles_source(start_date="2026-09-01", delay=0, **kw)


def set_bar(fake: FakeByma, i: int, o=0, h=0, low=0, c=0, v=0, t=None):
    for key, value in zip("ohlcv", (o, h, low, c, v), strict=True):
        fake.daily[key][i] = value
    if t is not None:
        fake.daily["t"][i] = t


def zeroed(panel: str, keep: int = 0) -> list[dict]:
    """Panel fixture rows with every row after the first ``keep`` zeroed, like a weekend."""
    fixture = load(panel)
    rows = fixture["data"] if isinstance(fixture, dict) else fixture
    for row in rows[keep:]:
        for k, v in list(row.items()):
            if isinstance(v, int | float) and k != "settlementType":
                row[k] = 0
        row.pop("tradeHour", None)
    return rows


# --- pure helpers -----------------------------------------------------------


def test_is_zero_bar():
    assert is_zero_bar({"open": 0, "high": 0, "low": 0, "close": 0, "volume": 0})
    assert is_zero_bar({"open": 0.0, "high": 0.0, "low": 0.0, "close": 0.0, "volume": 0})
    # no-trade bar: close carried forward -> keep
    assert not is_zero_bar({"open": 0, "high": 0, "low": 0, "close": 6685, "volume": 0})
    # traded bar with a zero open (seen in the wild) -> keep
    assert not is_zero_bar({"open": 0, "high": 10, "low": 9, "close": 9.5, "volume": 3})
    # volume without prices -> keep, someone traded
    assert not is_zero_bar({"open": 0, "high": 0, "low": 0, "close": 0, "volume": 5})
    # missing fields count as zero
    assert is_zero_bar({})


def test_is_weekend_and_reason():
    assert [is_weekend(date(2026, 10, d)) for d in range(19, 26)] == [
        False, False, False, False, False, True, True,
    ]  # fmt: skip
    assert closed_day_reason(SATURDAY) == "Saturday 2026-10-24: weekend, the market is closed"
    assert "Sunday" in closed_day_reason(date(2026, 10, 25))
    assert closed_day_reason(MONDAY) == (
        "Monday 2026-10-12: holiday, or the session has not started yet"
    )


def test_has_trading():
    assert not has_trading({"last_price": 0, "volume": 0})
    assert not has_trading({"last_price": None, "volume": None})
    assert not has_trading({})
    assert has_trading({"last_price": 10.5, "volume": 0})  # quoted price, no volume today
    assert has_trading({"last_price": 0, "volume": 7})


def test_format_days():
    days = [date(2026, 9, d) for d in (22, 16, 17)]
    assert format_days(days) == "2026-09-16, 2026-09-17, 2026-09-22"
    many = [date(2026, 9, d) for d in range(1, 9)]
    assert format_days(many) == (
        "2026-09-01, 2026-09-02, 2026-09-03, 2026-09-04, 2026-09-05 (+3 more)"
    )
    assert format_days([]) == ""


# --- candles ----------------------------------------------------------------


def test_zero_bar_dropped_and_warned_no_trade_bar_kept(rsps, run, tmp_path, warnings):
    fake = FakeByma(rsps)
    set_bar(fake, 1)  # 09-17: all zero -> dropped
    set_bar(fake, 2, c=6685)  # 09-18: no trade, close carried forward -> kept
    run(candles(symbols=["GGAL"]))

    dates = [d.isoformat() for (d,) in query(tmp_path, "select trade_date from byma.candles")]
    assert sorted(dates) == ["2026-09-16", "2026-09-18", "2026-09-21", "2026-09-22"]
    assert warnings() == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-17"
    ]


def test_every_bar_zero_loads_nothing(rsps, run, tmp_path, warnings):
    fake = FakeByma(rsps)
    for i in range(5):
        set_bar(fake, i)
    run(candles(symbols=["GGAL"]))

    assert "candles" not in tables(tmp_path)
    (msg,) = warnings()
    assert msg.startswith("GGAL 24HS D: dropped 5 all-zero bar(s)")
    assert msg.endswith("2026-09-16, 2026-09-17, 2026-09-18, 2026-09-21, 2026-09-22")


def test_weekend_bars(rsps, run, tmp_path, warnings):
    fake = FakeByma(rsps)
    set_bar(fake, 2, o=1, h=2, low=1, c=2, v=10, t=SAT_0919)  # weekend with data: keep, warn
    set_bar(fake, 3, t=SUN_0920)  # weekend, all zero: drop, warn
    run(candles(symbols=["GGAL"]))

    dates = {d.isoformat() for (d,) in query(tmp_path, "select trade_date from byma.candles")}
    assert "2026-09-19" in dates and "2026-09-20" not in dates
    assert sorted(warnings()) == [
        "GGAL 24HS D: 1 bar(s) with data dated on a weekend (kept, unexpected): 2026-09-19",
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-20; "
        "1 on weekends",
    ]


def test_range_with_only_weekends_or_no_data_is_silent(rsps, run, tmp_path, warnings):
    fake = FakeByma(rsps)
    fake.daily = {k: [] for k in "tohlcv"}  # every window answers "no_data"
    run(byma_candles_source(symbols=["GGAL"], start_date="2026-10-24", delay=0))  # a Saturday
    assert warnings() == []
    assert "candles" not in tables(tmp_path)


def test_clean_series_has_no_warnings(rsps, run, warnings):
    FakeByma(rsps)
    run(candles(symbols=["GGAL", "YPFD"]))
    assert warnings() == []


def test_index_zero_bars_dropped(rsps, run, tmp_path, warnings):
    fake = FakeByma(rsps)  # index history is served from the same daily series
    set_bar(fake, 3)
    set_bar(fake, 4)
    run(candles(symbols=["GGAL"], include_indices=["M"]))

    assert query(tmp_path, "select count(*) from byma.index_candles") == [(3,)]
    assert "M D: dropped 2 all-zero bar(s) (no prices, no volume) on 2026-09-21, 2026-09-22" in (
        warnings()
    )


def test_zero_bar_warned_again_inside_lookback(rsps, run, warnings, caplog):
    fake = FakeByma(rsps)
    set_bar(fake, 4)  # last bar zero: stays inside the 3-day lookback window
    run(candles(symbols=["GGAL"]))
    caplog.clear()
    run(candles(symbols=["GGAL"]))
    assert warnings() == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-22"
    ]


def test_intraday_daily_bars_warn_once_per_series(rsps, run, warnings):
    fake = FakeByma(rsps)
    fake.intraday_ts = list(fake.daily["t"])  # intraday request answered with daily bars
    run(candles(symbols=["GGAL"], resolutions=["5"], chunk_days_intraday=2))
    assert warnings() == ["GGAL 24HS 5: BYMA served daily bars for an intraday resolution; skipped"]


# --- snapshots --------------------------------------------------------------


def snapshots(**kw):
    return byma_snapshots_source(delay=0, **kw)


def test_weekend_snapshot_all_zero(rsps, run, tmp_path, warnings, monkeypatch):
    monkeypatch.setattr(byma_source, "market_today", lambda: SATURDAY)
    for panel in ep.PANELS:
        rsps.post(PREFIX + panel, json=zeroed(panel))
    quote = load(fixture_name(ep.QUOTE.path))
    quote["data"] = [{**quote["data"][0], "settlementPrice": 0, "volume": 0, "volumeAmount": 0}]
    rsps.post(PREFIX + ep.QUOTE.path, json=quote)
    run(snapshots(symbols=["GGAL"]))

    assert "panels" not in tables(tmp_path)
    assert "quotes" not in tables(tmp_path)
    assert query(tmp_path, "select count(*) from byma.instruments") == [(12,)]
    reason = "Saturday 2026-10-24: weekend, the market is closed"
    assert sorted(warnings()) == sorted(
        [f"panel {p}: all 3 row(s) are zero ({reason}); nothing appended" for p in ep.PANELS]
        + [f"quote GGAL 24HS: all 1 row(s) are zero ({reason}); nothing appended"]
    )


def test_weekday_all_zero_mentions_holiday(rsps, run, warnings, monkeypatch):
    monkeypatch.setattr(byma_source, "market_today", lambda: MONDAY)
    rsps.post(PREFIX + "etf", json=zeroed("etf"))
    run(snapshots(panels=["etf"]))
    assert warnings() == [
        "panel etf: all 3 row(s) are zero (Monday 2026-10-12: holiday, or the session has "
        "not started yet); nothing appended"
    ]


def test_partially_untraded_panel_is_not_a_warning(rsps, run, tmp_path, warnings):
    rsps.post(PREFIX + "etf", json=zeroed("etf", keep=1))
    run(snapshots(panels=["etf"]))
    assert warnings() == []
    assert query(tmp_path, "select count(*) from byma.panels") == [(1,)]
    assert query(tmp_path, "select count(*) from byma.instruments") == [(3,)]


def test_empty_answers_warn(rsps, run, tmp_path, warnings):
    rsps.post(PREFIX + "etf", json=[])
    rsps.post(PREFIX + ep.QUOTE.path, json={"data": []})
    run(snapshots(symbols=["NOPE"], panels=["etf"]))
    assert sorted(warnings()) == [
        "BYMA returned no rows for panel etf",
        "BYMA returned no rows for quote NOPE 24HS",
    ]
    assert not {"panels", "quotes", "instruments"} & tables(tmp_path)


def test_skip_untraded_off_keeps_zero_rows_but_warns(rsps, run, tmp_path, warnings, monkeypatch):
    monkeypatch.setattr(byma_source, "market_today", lambda: SATURDAY)
    rsps.post(PREFIX + "etf", json=zeroed("etf"))
    run(snapshots(panels=["etf"], skip_untraded=False))
    assert query(tmp_path, "select count(*) from byma.panels") == [(3,)]
    (msg,) = warnings()
    assert msg.endswith("; kept (skip_untraded is off)")
