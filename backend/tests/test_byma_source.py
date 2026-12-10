from collections.abc import Iterator
from pathlib import Path
from typing import Any

import dlt
import duckdb
import pendulum
import pytest
import responses
from dlt.extract.source import DltSource
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from app.etl.sources import byma
from app.etl.sources.byma import (
    MAX_HISTORY_DAYS,
    byma_candles_source,
)
from app.market import BUENOS_AIRES, BYMA, MarketCalendar, date_chunks
from tests.byma_fixtures import DAILY, FakeByma, PipelineFactory, load

PINNED = MarketCalendar(clock=lambda: pendulum.datetime(2026, 10, 24, 15))


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture
def make_pipeline(tmp_path: Path) -> PipelineFactory:
    def make(name: str = "byma_test") -> dlt.Pipeline:
        return dlt.pipeline(
            pipeline_name=name,
            destination=dlt.destinations.duckdb(str(tmp_path / "w.duckdb")),
            dataset_name="byma",
            pipelines_dir=str(tmp_path / "dlt"),
        )

    return make


def _panel_rows(panel: str) -> list[dict[str, Any]]:
    fixture = load(panel)
    return fixture["data"] if isinstance(fixture, dict) else fixture


def query(tmp_path: Path, sql: str) -> list[tuple[Any, ...]]:
    with duckdb.connect(str(tmp_path / "w.duckdb"), read_only=True) as connection:
        return connection.execute(sql).fetchall()


def candles(**options: Any) -> DltSource:
    return byma_candles_source(start_date="2026-09-01", delay=0, **options)


def test_candles_load_and_rerun_is_idempotent(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock)
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL", "YPFD"], include_indices=["M"]))

    assert query(tmp_path, "select count(*) from byma.candles") == [(10,)]
    assert query(tmp_path, "select count(*) from byma.index_candles") == [(5,)]
    assert query(
        tmp_path,
        "select count(*) from (select distinct symbol, settlement, resolution, ts_utc"
        " from byma.candles)",
    ) == [(10,)]
    assert {c["symbol"] for c in fake.history_calls} == {"GGAL 24HS", "YPFD 24HS", "M"}
    row = query(
        tmp_path,
        "select symbol, settlement, resolution, trade_date, volume from byma.candles"
        " order by ts_utc, symbol limit 1",
    )[0]
    assert row[0] == "GGAL" and row[1] == "24HS" and row[2] == "D"
    assert row[3].isoformat() == "2026-09-16" and row[4] == 1009667

    # Second run: only the lookback window is requested, and merge adds no duplicates.
    fake.history_calls.clear()
    pipeline.run(candles(symbols=["GGAL", "YPFD"], include_indices=["M"]))
    assert query(tmp_path, "select count(*) from byma.candles") == [(10,)]
    assert query(tmp_path, "select count(*) from byma.index_candles") == [(5,)]
    last_bar = DAILY["t"][-1]
    assert all(int(c["from"]) == last_bar - 3 * 86400 for c in fake.history_calls)


def test_new_symbol_is_backfilled_from_start_date(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock)
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"]))

    fake.history_calls.clear()
    pipeline.run(candles(symbols=["GGAL", "YPFD"]))
    ypfd_calls = [c for c in fake.history_calls if c["symbol"] == "YPFD 24HS"]
    assert int(ypfd_calls[0]["from"]) == int(BYMA.day_start("2026-09-01").timestamp())
    assert query(tmp_path, "select symbol, count(*) from byma.candles group by 1 order by 1") == [
        ("GGAL", 5),
        ("YPFD", 5),
    ]


def test_empty_symbols_discovers_universe_from_panels(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock)
    make_pipeline().run(candles(panels=["leading-equity"]))
    expected = {f"{r['symbol']} 24HS" for r in load("leading-equity")["data"]}
    assert {c["symbol"] for c in fake.history_calls} == expected


def test_intraday_skipped_when_market_closed_and_today_loaded(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock, market_open=False)
    # A bar from earlier today in market time. Just after midnight "10 minutes ago" is yesterday,
    # and a bar at midnight reads as a daily bar, so stay at least a minute into the day.
    now = pendulum.now(BUENOS_AIRES)
    bar = max(now.subtract(minutes=10), now.start_of("day").add(minutes=1))
    fake.intraday_ts = [int(bar.timestamp())]
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"], resolutions=["5"]))
    assert query(tmp_path, "select resolution, count(*) from byma.candles group by 1") == [("5", 1)]

    fake.history_calls.clear()
    pipeline.run(candles(symbols=["GGAL"], resolutions=["5"]))
    assert fake.history_calls == []


def test_history_requests_are_chunked(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory
) -> None:
    fake = FakeByma(api_mock)
    source = byma_candles_source(
        symbols=["GGAL"], start_date="2024-01-01", chunk_days_daily=100, delay=0
    )
    make_pipeline().run(source)
    windows = [(int(c["from"]), int(c["to"])) for c in fake.history_calls]
    assert len(windows) > 5
    assert all(b - a <= 100 * 86400 for a, b in windows)
    assert all(windows[i][1] == windows[i + 1][0] for i in range(len(windows) - 1))


def _first_from(fake: FakeByma, symbol: str = "GGAL 24HS") -> int:
    return min(int(c["from"]) for c in fake.history_calls if c["symbol"] == symbol)


def test_default_first_load_is_two_weeks(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory
) -> None:
    fake = FakeByma(api_mock)
    make_pipeline().run(byma_candles_source(symbols=["GGAL"], delay=0, market=PINNED))
    expected = PINNED.day_start(PINNED.today().subtract(days=14))
    assert _first_from(fake) == int(expected.timestamp())
    assert len(fake.history_calls) == 1


def test_start_date_is_clamped_to_retention(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory
) -> None:
    fake = FakeByma(api_mock)
    source = byma_candles_source(symbols=["GGAL"], start_date="2015-01-01", delay=0, market=PINNED)
    make_pipeline().run(source)
    oldest = PINNED.day_start(PINNED.today().subtract(days=MAX_HISTORY_DAYS))
    assert _first_from(fake) == int(oldest.timestamp())


def test_intraday_answered_with_daily_bars_is_not_stored(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock)
    fake.intraday_ts = DAILY["t"]  # what the live API does for 1/5/60 today
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"], resolutions=["D", "5"]))
    assert {c["resolution"] for c in fake.history_calls} == {"D", "5"}
    assert query(tmp_path, "select resolution, count(*) from byma.candles group by 1") == [("D", 5)]


def test_date_chunks() -> None:
    start = pendulum.datetime(2024, 1, 1)
    chunks = list(date_chunks(start, start.add(days=10), 4))
    assert len(chunks) == 3
    assert chunks[0][0] == int(start.timestamp())
    assert chunks[-1][1] == int(start.add(days=10).timestamp())


def test_invalid_resolution_rejected() -> None:
    with pytest.raises(ValueError, match="resolution"):
        byma_candles_source(symbols=["GGAL"], resolutions=["15"])


def test_instruments_refreshed_from_panels(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    FakeByma(api_mock)
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"], panels=["leading-equity", "cedears"]))
    rows = _panel_rows("leading-equity") + _panel_rows("cedears")
    assert query(tmp_path, "select count(*) from byma.instruments") == [(len(rows),)]
    assert query(tmp_path, "select distinct panel from byma.instruments order by 1") == [
        ("cedears",),
        ("leading-equity",),
    ]

    pipeline.run(candles(symbols=["GGAL"], panels=["leading-equity", "cedears"]))
    assert query(tmp_path, "select count(*) from byma.instruments") == [(len(rows),)]
    panel_calls = [c for c in api_mock.calls if (c.request.url or "").endswith("/cedears")]
    assert len(panel_calls) == 2  # one per run, though tickers and instruments both read it


def test_unknown_panel_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown panels"):
        byma_candles_source(symbols=["GGAL"], panels=["nope"])


def test_byma_pipeline_through_api(client: TestClient, api_mock: responses.RequestsMock) -> None:
    FakeByma(api_mock)
    params = {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0}
    pipeline_id = client.post(
        "/api/pipelines",
        json={"name": "byma", "source": "byma_candles", "dataset": "byma", "params": params},
    ).json()["id"]
    run = client.post(f"/api/pipelines/{pipeline_id}/run").json()
    run = client.get(f"/api/runs/{run['id']}").json()
    assert run["status"] == "success", run["error"]
    assert run["rows_loaded"] == 11  # 5 bars + 3 instruments and their names (leading-equity)
    tables = client.get("/api/data/tables").json()
    assert {"schema_name": "byma", "table_name": "candles", "row_count": 5} in tables


def test_cli_creates_pipeline_and_runs(
    api_mock: responses.RequestsMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import db, warehouse
    from app.config import get_settings
    from scripts import load_byma

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    warehouse.close()
    try:
        FakeByma(api_mock)
        runner = CliRunner()
        argv = ["candles", "--symbols", "GGAL", "--since", "2026-09-01", "--resolution", "D"]
        first = runner.invoke(load_byma.cli, argv)
        assert first.exit_code == 0, first.output
        assert "Run 1: success rows_loaded=11" in first.output  # 5 bars, 3 instruments, 3 names
        refreshed = runner.invoke(load_byma.cli, [*argv, "--full-refresh"])
        assert refreshed.exit_code == 0, refreshed.output
        with warehouse.cursor() as duck_cursor:
            assert duck_cursor.execute("select count(*) from byma.candles").fetchall() == [(5,)]
    finally:
        warehouse.close()
        get_settings.cache_clear()
        db.get_engine.cache_clear()


def test_names_are_looked_up_once_per_ticker(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock)
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"], panels=["leading-equity", "cedears"]))

    # Pesos lines only: AALC (cable) and AALD (MEP) share AAL's name.
    assert sorted(fake.profile_calls) == ["AAL", "ALUA", "BBAR", "BMA"]
    rows = query(
        tmp_path, "select symbol, name, home_symbol, home_market from byma.instrument_names"
    )
    assert ("BMA", "BANCO MACRO S.A.", None, "BYMA") in rows
    assert ("ALUA", None, None, None) in rows

    fake.profile_calls.clear()
    pipeline.run(candles(symbols=["GGAL"], panels=["leading-equity", "cedears"]))
    assert fake.profile_calls == []


def test_failed_name_lookups_are_retried_next_run(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory, tmp_path: Path
) -> None:
    fake = FakeByma(api_mock)
    fake.failing_profiles.add("ALUA")
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"]))
    assert "ALUA" not in {
        row[0] for row in query(tmp_path, "select symbol from byma.instrument_names")
    }

    fake.failing_profiles.clear()
    fake.profiles["ALUA"] = {"denominacion": "ALUAR ALUMINIO ARGENTINO S.A.I.C."}
    fake.profile_calls.clear()
    pipeline.run(candles(symbols=["GGAL"]))
    assert fake.profile_calls == ["ALUA"]
    assert ("ALUA", "ALUAR ALUMINIO ARGENTINO S.A.I.C.") in query(
        tmp_path, "select symbol, name from byma.instrument_names"
    )


def test_names_can_be_skipped(
    api_mock: responses.RequestsMock, make_pipeline: PipelineFactory
) -> None:
    fake = FakeByma(api_mock)
    make_pipeline().run(candles(symbols=["GGAL"], names=False))
    assert fake.profile_calls == []


def test_home_symbol_only_when_it_differs() -> None:
    profile = byma.SecurityProfile.model_validate(
        {"denominacion": " BERKSHIRE HATHAWAY ", "simboloMercado": "BRK/B", "mercadoOrigen": "NYSE"}
    )
    row = byma.InstrumentName.of("BRKB", profile)
    assert (row.name, row.home_symbol, row.home_market) == ("BERKSHIRE HATHAWAY", "BRK/B", "NYSE")
    same = byma.SecurityProfile.model_validate({"simboloMercado": "BMA"})
    assert byma.InstrumentName.of("BMA", same).home_symbol is None
