"""All-zero data from BYMA (weekends, holidays, untraded instruments): filters + warnings."""

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import dlt
import duckdb
import pendulum
import pytest
import responses
from dlt.extract.source import DltSource

from app.etl.sources.byma import (
    Candle,
    MarketRow,
    Settlement,
    byma_candles_source,
    byma_snapshots_source,
    endpoints,
    format_days,
)
from app.market import MarketCalendar, is_weekend
from tests.byma_fixtures import PREFIX, FakeByma, fixture_name, load

# Markets with a pinned clock (15:00 UTC = noon in Buenos Aires).
SATURDAY = MarketCalendar(clock=lambda: pendulum.datetime(2026, 10, 24, 15))
MONDAY = MarketCalendar(clock=lambda: pendulum.datetime(2026, 10, 12, 15))
# DAILY fixture bars: Wed 09-16, Thu 09-17, Fri 09-18, Mon 09-21, Tue 09-22 (03:00 UTC).
SAT_0919 = int(pendulum.datetime(2026, 9, 19, 3).timestamp())
SUN_0920 = int(pendulum.datetime(2026, 9, 20, 3).timestamp())


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture
def warnings(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    caplog.set_level(logging.INFO, logger="app")

    def get() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]

    return get


@pytest.fixture
def run(tmp_path: Path) -> Callable[[DltSource], None]:
    database_path = tmp_path / "w.duckdb"

    def run_source(source: DltSource) -> None:
        dlt.pipeline(
            pipeline_name="zero",
            destination=dlt.destinations.duckdb(str(database_path)),
            dataset_name="byma",
            pipelines_dir=str(tmp_path / "dlt"),
        ).run(source)

    return run_source


def query(tmp_path: Path, sql: str) -> list[tuple[Any, ...]]:
    with duckdb.connect(str(tmp_path / "w.duckdb"), read_only=True) as connection:
        return connection.execute(sql).fetchall()


def tables(tmp_path: Path) -> set[str]:
    return {t for (t,) in query(tmp_path, "select table_name from duckdb_tables()")}


def candles(**options: Any) -> DltSource:
    return byma_candles_source(start_date="2026-09-01", delay=0, **options)


def set_bar(
    fake: FakeByma,
    index: int,
    opening: float = 0,
    high: float = 0,
    low: float = 0,
    close: float = 0,
    volume: float = 0,
    timestamp: int | None = None,
) -> None:
    for key, value in zip("ohlcv", (opening, high, low, close, volume), strict=True):
        fake.daily[key][index] = value
    if timestamp is not None:
        fake.daily["t"][index] = timestamp


def zeroed(panel: str, keep: int = 0) -> list[dict[str, Any]]:
    """Panel fixture rows with every row after the first ``keep`` zeroed, like a weekend."""
    fixture = load(panel)
    rows = fixture["data"] if isinstance(fixture, dict) else fixture
    for row in rows[keep:]:
        for k, v in list(row.items()):
            if isinstance(v, int | float) and k != "settlementType":
                row[k] = 0
        row.pop("tradeHour", None)
    return rows


def bar(
    opening: float = 0, high: float = 0, low: float = 0, close: float = 0, volume: int = 0
) -> Candle:
    timestamp = pendulum.datetime(2026, 9, 16, 3)
    return Candle(
        symbol="X",
        settlement=Settlement.T24,
        resolution="D",
        ts_utc=timestamp,
        trade_date=timestamp.date(),
        open=opening,
        high=high,
        low=low,
        close=close,
        volume=volume,
    )


def test_candle_is_zero() -> None:
    assert bar().is_zero()
    assert not bar(close=6685).is_zero()  # no-trade bar: close carried forward -> keep
    assert not bar(high=10, low=9, close=9.5, volume=3).is_zero()  # traded with a zero open -> keep
    assert not bar(volume=5).is_zero()  # volume without prices -> keep, someone traded


def test_weekends_and_closed_reason() -> None:
    week = [pendulum.date(2026, 10, d) for d in range(19, 26)]
    assert [is_weekend(d) for d in week] == [False] * 5 + [True] * 2
    assert SATURDAY.closed_reason() == "Saturday 2026-10-24: weekend, the market is closed"
    assert "Sunday" in SATURDAY.closed_reason(pendulum.date(2026, 10, 25))
    assert MONDAY.closed_reason() == (
        "Monday 2026-10-12: holiday, or the session has not started yet"
    )


def test_market_row_has_trading() -> None:
    def row(**fields: object) -> MarketRow:
        return MarketRow.model_validate({"symbol": "X", **fields})

    assert not row(settlementPrice=0, volume=0).has_trading()
    assert not row(settlementPrice=None, volume=None).has_trading()
    assert not row().has_trading()
    assert row(settlementPrice=10.5, volume=0).has_trading()  # quoted price, no volume today
    assert row(settlementPrice=0, volume=7).has_trading()


def test_format_days() -> None:
    days = [pendulum.date(2026, 9, d) for d in (22, 16, 17)]
    assert format_days(days) == "2026-09-16, 2026-09-17, 2026-09-22"
    many = [pendulum.date(2026, 9, d) for d in range(1, 9)]
    assert format_days(many) == (
        "2026-09-01, 2026-09-02, 2026-09-03, 2026-09-04, 2026-09-05 (+3 more)"
    )
    assert format_days([]) == ""


def test_zero_bar_dropped_and_warned_no_trade_bar_kept(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)
    set_bar(fake, 1)  # 09-17: all zero -> dropped
    set_bar(fake, 2, close=6685)  # 09-18: no trade, close carried forward -> kept
    run(candles(symbols=["GGAL"]))

    dates = [d.isoformat() for (d,) in query(tmp_path, "select trade_date from byma.candles")]
    assert sorted(dates) == ["2026-09-16", "2026-09-18", "2026-09-21", "2026-09-22"]
    assert warnings() == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-17"
    ]


def test_every_bar_zero_loads_nothing(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)
    for i in range(5):
        set_bar(fake, i)
    run(candles(symbols=["GGAL"]))

    assert "candles" not in tables(tmp_path)
    (message,) = warnings()
    assert message.startswith("GGAL 24HS D: dropped 5 all-zero bar(s)")
    assert message.endswith("2026-09-16, 2026-09-17, 2026-09-18, 2026-09-21, 2026-09-22")


def test_weekend_bars(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)
    set_bar(
        fake, 2, opening=1, high=2, low=1, close=2, volume=10, timestamp=SAT_0919
    )  # weekend with data: keep, warn
    set_bar(fake, 3, timestamp=SUN_0920)  # weekend, all zero: drop, warn
    run(candles(symbols=["GGAL"]))

    dates = {d.isoformat() for (d,) in query(tmp_path, "select trade_date from byma.candles")}
    assert "2026-09-19" in dates and "2026-09-20" not in dates
    assert sorted(warnings()) == [
        "GGAL 24HS D: 1 bar(s) with data dated on a weekend (kept, unexpected): 2026-09-19",
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-20; "
        "1 on weekends",
    ]


def test_range_with_only_weekends_or_no_data_is_silent(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)
    fake.daily = {k: [] for k in "tohlcv"}  # every window answers "no_data"
    run(byma_candles_source(symbols=["GGAL"], start_date="2026-10-24", delay=0))  # a Saturday
    assert warnings() == []
    assert "candles" not in tables(tmp_path)


def test_clean_series_has_no_warnings(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    warnings: Callable[[], list[str]],
) -> None:
    FakeByma(api_mock)
    run(candles(symbols=["GGAL", "YPFD"]))
    assert warnings() == []


def test_index_zero_bars_dropped(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)  # index history is served from the same daily series
    set_bar(fake, 3)
    set_bar(fake, 4)
    run(candles(symbols=["GGAL"], include_indices=["M"]))

    assert query(tmp_path, "select count(*) from byma.index_candles") == [(3,)]
    assert "M D: dropped 2 all-zero bar(s) (no prices, no volume) on 2026-09-21, 2026-09-22" in (
        warnings()
    )


def test_zero_bar_inside_lookback_is_warned_once(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    warnings: Callable[[], list[str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeByma(api_mock)
    set_bar(fake, 4)  # last bar zero: stays inside the 3-day lookback window
    run(candles(symbols=["GGAL"]))
    assert len(warnings()) == 1
    caplog.clear()
    run(candles(symbols=["GGAL"]))
    assert warnings() == []


def test_series_of_only_zero_bars_resumes_after_them(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    warnings: Callable[[], list[str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeByma(api_mock)
    for i in range(5):
        set_bar(fake, i)
    run(candles(symbols=["GGAL"]))
    assert fake.history_calls[0]["from"] == str(int(pendulum.datetime(2026, 9, 1, 3).timestamp()))
    caplog.clear()
    fake.history_calls.clear()

    run(candles(symbols=["GGAL"]))
    assert warnings() == []
    # The last zero bar (09-22) minus the 3-day lookback, not start_date again.
    assert fake.history_calls[0]["from"] == str(int(pendulum.datetime(2026, 9, 19, 3).timestamp()))


def test_newer_zero_bar_is_warned(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    warnings: Callable[[], list[str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeByma(api_mock)
    set_bar(fake, 3)
    set_bar(fake, 4)
    full = {k: list(v) for k, v in fake.daily.items()}
    fake.daily = {k: v[:4] for k, v in full.items()}  # 09-22 not published yet
    run(candles(symbols=["GGAL"]))
    assert warnings() == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-21"
    ]
    caplog.clear()

    fake.daily = full
    run(candles(symbols=["GGAL"]))
    assert warnings() == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-22"
    ]


def test_intraday_daily_bars_warn_once_per_series(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)
    fake.intraday_ts = [int(t) for t in fake.daily["t"]]
    run(candles(symbols=["GGAL"], resolutions=["5"], chunk_days_intraday=2))
    assert warnings() == ["GGAL 24HS 5: BYMA served daily bars for an intraday resolution; skipped"]


def test_transient_server_error_skips_only_that_series(
    api_mock: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    fake = FakeByma(api_mock)
    fake.failing = {"YPFD 24HS": 503}
    run(candles(symbols=["GGAL", "YPFD"], retry_attempts=1))
    assert query(tmp_path, "select distinct symbol from byma.candles") == [("GGAL",)]
    assert warnings() == [
        "YPFD 24HS D: BYMA answered HTTP 503 after retries; series skipped until the next run"
    ]


def test_client_errors_still_fail_the_run(
    api_mock: responses.RequestsMock, run: Callable[[DltSource], None]
) -> None:
    fake = FakeByma(api_mock)
    fake.failing = {"YPFD 24HS": 400}
    with pytest.raises(Exception, match="HTTP 400"):
        run(candles(symbols=["GGAL", "YPFD"], retry_attempts=1))


def snapshots(**options: Any) -> DltSource:
    return byma_snapshots_source(delay=0, **options)


@pytest.fixture
def open_market(api_mock: responses.RequestsMock) -> responses.RequestsMock:
    """BYMA reports the market open, so snapshot runs read quotes and panels."""
    api_mock.get(PREFIX + endpoints.MARKET_OPEN.path, json=True)
    return api_mock


def test_weekend_snapshot_all_zero(
    open_market: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    for panel in endpoints.PANELS:
        open_market.post(PREFIX + panel, json=zeroed(panel))
    quote = load(fixture_name(endpoints.QUOTE.path))
    quote["data"] = [{**quote["data"][0], "settlementPrice": 0, "volume": 0, "volumeAmount": 0}]
    open_market.post(PREFIX + endpoints.QUOTE.path, json=quote)
    run(snapshots(symbols=["GGAL"], market=SATURDAY))

    assert "panels" not in tables(tmp_path)
    assert "quotes" not in tables(tmp_path)
    assert query(tmp_path, "select count(*) from byma.instruments") == [(12,)]
    reason = "Saturday 2026-10-24: weekend, the market is closed"
    assert sorted(warnings()) == sorted(
        [f"panel {p}: all 3 row(s) are zero ({reason}); nothing appended" for p in endpoints.PANELS]
        + [f"quote GGAL 24HS: all 1 row(s) are zero ({reason}); nothing appended"]
    )


def test_weekday_all_zero_mentions_holiday(
    open_market: responses.RequestsMock,
    run: Callable[[DltSource], None],
    warnings: Callable[[], list[str]],
) -> None:
    open_market.post(PREFIX + "etf", json=zeroed("etf"))
    run(snapshots(panels=["etf"], market=MONDAY))
    assert warnings() == [
        "panel etf: all 3 row(s) are zero (Monday 2026-10-12: holiday, or the session has "
        "not started yet); nothing appended"
    ]


def test_partially_untraded_panel_is_not_a_warning(
    open_market: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    open_market.post(PREFIX + "etf", json=zeroed("etf", keep=1))
    run(snapshots(panels=["etf"]))
    assert warnings() == []
    assert query(tmp_path, "select count(*) from byma.panels") == [(1,)]
    assert query(tmp_path, "select count(*) from byma.instruments") == [(3,)]


def test_empty_answers_warn(
    open_market: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    open_market.post(PREFIX + "etf", json=[])
    open_market.post(PREFIX + endpoints.QUOTE.path, json={"data": []})
    run(snapshots(symbols=["NOPE"], panels=["etf"]))
    assert sorted(warnings()) == [
        "BYMA returned no rows for panel etf",
        "BYMA returned no rows for quote NOPE 24HS",
    ]
    assert not {"panels", "quotes", "instruments"} & tables(tmp_path)


def test_skip_untraded_off_keeps_zero_rows_but_warns(
    open_market: responses.RequestsMock,
    run: Callable[[DltSource], None],
    tmp_path: Path,
    warnings: Callable[[], list[str]],
) -> None:
    open_market.post(PREFIX + "etf", json=zeroed("etf"))
    run(snapshots(panels=["etf"], skip_untraded=False, market=SATURDAY))
    assert query(tmp_path, "select count(*) from byma.panels") == [(3,)]
    (message,) = warnings()
    assert message.endswith("; kept (skip_untraded is off)")
