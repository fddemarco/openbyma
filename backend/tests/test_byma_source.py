import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import dlt
import duckdb
import pytest
import responses

from app.etl.sources.byma import byma_candles_source, byma_snapshots_source
from app.etl.sources.byma import endpoints as ep
from app.etl.sources.byma.source import MAX_HISTORY_DAYS, date_chunks, market_start
from app.etl.sources.byma.transforms import MARKET_TZ, has_trading, normalise_panel_row
from tests.byma_fixtures import fixture_name, load

PREFIX = ep.BASE_URL + ep.API_PREFIX
DAILY = load(fixture_name(ep.HISTORY.path))  # 5 bars, 2026-09-16 .. 2026-09-22


class FakeByma:
    """Serves fixtures; history answers only bars inside the requested range."""

    def __init__(self, rsps: responses.RequestsMock, market_open: bool = True) -> None:
        self.history_calls: list[dict[str, str]] = []
        self.intraday_ts: list[int] = []
        rsps.add_callback(responses.GET, PREFIX + ep.HISTORY.path, callback=self._history)
        rsps.add_callback(responses.GET, PREFIX + ep.INDEX_HISTORY.path, callback=self._history)
        rsps.get(PREFIX + ep.MARKET_OPEN.path, json=market_open)
        rsps.post(PREFIX + ep.QUOTE.path, json=load(fixture_name(ep.QUOTE.path)))
        for panel in ep.PANELS:
            rsps.post(PREFIX + panel, json=load(panel))

    def _history(self, request):
        q = {k: v[0] for k, v in parse_qs(urlparse(request.url).query).items()}
        self.history_calls.append(q)
        frm, to = int(q["from"]), int(q["to"])
        if q["resolution"] == "D":
            series = {k: DAILY[k] for k in "tohlcv"}
        else:
            n = len(self.intraday_ts)
            series = {"t": self.intraday_ts, **{k: [100] * n for k in "ohlcv"}}
        keep = [i for i, t in enumerate(series["t"]) if frm <= t <= to]
        if not keep:
            return 200, {}, json.dumps({"s": "no_data"})
        body = {"s": "ok", **{k: [v[i] for i in keep] for k, v in series.items()}}
        return 200, {}, json.dumps(body)


@pytest.fixture
def rsps():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as r:
        yield r


@pytest.fixture
def make_pipeline(tmp_path):
    def make(name: str = "byma_test"):
        return dlt.pipeline(
            pipeline_name=name,
            destination=dlt.destinations.duckdb(str(tmp_path / "w.duckdb")),
            dataset_name="byma",
            pipelines_dir=str(tmp_path / "dlt"),
        )

    return make


def _rows(panel: str) -> list[dict]:
    fixture = load(panel)
    return fixture["data"] if isinstance(fixture, dict) else fixture


def query(tmp_path, sql: str):
    with duckdb.connect(str(tmp_path / "w.duckdb"), read_only=True) as con:
        return con.execute(sql).fetchall()


def candles(**kw):
    return byma_candles_source(start_date="2026-09-01", delay=0, **kw)


def test_candles_load_and_rerun_is_idempotent(rsps, make_pipeline, tmp_path):
    fake = FakeByma(rsps)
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


def test_new_symbol_is_backfilled_from_start_date(rsps, make_pipeline, tmp_path):
    fake = FakeByma(rsps)
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"]))

    fake.history_calls.clear()
    pipeline.run(candles(symbols=["GGAL", "YPFD"]))
    ypfd = [c for c in fake.history_calls if c["symbol"] == "YPFD 24HS"]
    assert int(ypfd[0]["from"]) == int(market_start("2026-09-01").timestamp())
    assert query(tmp_path, "select symbol, count(*) from byma.candles group by 1 order by 1") == [
        ("GGAL", 5),
        ("YPFD", 5),
    ]


def test_empty_symbols_discovers_universe_from_panels(rsps, make_pipeline, tmp_path):
    fake = FakeByma(rsps)
    make_pipeline().run(candles(panels=["leading-equity"]))
    expected = {f"{r['symbol']} 24HS" for r in load("leading-equity")["data"]}
    assert {c["symbol"] for c in fake.history_calls} == expected


def test_intraday_skipped_when_market_closed_and_today_loaded(rsps, make_pipeline, tmp_path):
    fake = FakeByma(rsps, market_open=False)
    fake.intraday_ts = [int((datetime.now(UTC) - timedelta(minutes=10)).timestamp())]
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"], resolutions=["5"]))
    assert query(tmp_path, "select resolution, count(*) from byma.candles group by 1") == [("5", 1)]

    fake.history_calls.clear()
    pipeline.run(candles(symbols=["GGAL"], resolutions=["5"]))
    assert fake.history_calls == []


def test_history_requests_are_chunked(rsps, make_pipeline):
    fake = FakeByma(rsps)
    src = byma_candles_source(
        symbols=["GGAL"], start_date="2024-01-01", chunk_days_daily=100, delay=0
    )
    make_pipeline().run(src)
    windows = [(int(c["from"]), int(c["to"])) for c in fake.history_calls]
    assert len(windows) > 5
    assert all(b - a <= 100 * 86400 for a, b in windows)
    assert all(windows[i][1] == windows[i + 1][0] for i in range(len(windows) - 1))


def _first_from(fake, symbol="GGAL 24HS") -> int:
    return min(int(c["from"]) for c in fake.history_calls if c["symbol"] == symbol)


def test_default_first_load_is_two_weeks(rsps, make_pipeline):
    fake = FakeByma(rsps)
    make_pipeline().run(byma_candles_source(symbols=["GGAL"], delay=0))
    today = datetime.now(MARKET_TZ).date()
    assert _first_from(fake) == int(market_start(today - timedelta(days=14)).timestamp())
    assert len(fake.history_calls) == 1


def test_start_date_is_clamped_to_retention(rsps, make_pipeline):
    fake = FakeByma(rsps)
    make_pipeline().run(byma_candles_source(symbols=["GGAL"], start_date="2015-01-01", delay=0))
    today = datetime.now(MARKET_TZ).date()
    oldest = market_start(today - timedelta(days=MAX_HISTORY_DAYS))
    assert _first_from(fake) == int(oldest.timestamp())


def test_intraday_answered_with_daily_bars_is_not_stored(rsps, make_pipeline, tmp_path):
    fake = FakeByma(rsps)
    fake.intraday_ts = DAILY["t"]  # what the live API does for 1/5/60 today
    pipeline = make_pipeline()
    pipeline.run(candles(symbols=["GGAL"], resolutions=["D", "5"]))
    assert {c["resolution"] for c in fake.history_calls} == {"D", "5"}
    assert query(tmp_path, "select resolution, count(*) from byma.candles group by 1") == [("D", 5)]


def test_date_chunks():
    start = datetime(2024, 1, 1, tzinfo=UTC)
    chunks = list(date_chunks(start, start + timedelta(days=10), 4))
    assert len(chunks) == 3
    assert chunks[0][0] == int(start.timestamp())
    assert chunks[-1][1] == int((start + timedelta(days=10)).timestamp())


def test_invalid_resolution_rejected():
    with pytest.raises(ValueError, match="resolution"):
        byma_candles_source(symbols=["GGAL"], resolutions=["15"])


def test_snapshots_load(rsps, make_pipeline, tmp_path):
    FakeByma(rsps)
    pipeline = make_pipeline()
    pipeline.run(byma_snapshots_source(symbols=["GGAL"], delay=0))

    assert query(tmp_path, "select symbol, last_price, volume, trades from byma.quotes") == [
        ("GGAL", 5830.0, 921069, 2966)
    ]
    traded = {p: sum(map(has_trading, map(normalise_panel_row, _rows(p)))) for p in ep.PANELS}
    assert traded["cedears"] == 2  # the fixture has one untraded CEDEAR row
    expected = sorted(traded.items())
    assert query(tmp_path, "select panel, count(*) from byma.panels group by 1 order by 1") == (
        expected
    )
    assert query(tmp_path, "select count(*) from byma.instruments") == [(12,)]

    # Snapshots append; instruments merge on (symbol, settlement).
    pipeline.run(byma_snapshots_source(symbols=["GGAL"], delay=0))
    assert query(tmp_path, "select count(*) from byma.panels") == [(2 * sum(traded.values()),)]
    assert query(tmp_path, "select count(distinct snapshot_at) from byma.quotes") == [(2,)]
    assert query(tmp_path, "select count(*) from byma.instruments") == [(12,)]


def test_snapshots_skip_untraded_rows_but_keep_instruments(rsps, make_pipeline, tmp_path):
    zeroed = load("leading-equity")
    for r in zeroed["data"]:
        r.update(settlementPrice=0, volume=0, volumeAmount=0)
    rsps.post(PREFIX + "leading-equity", json=zeroed)
    rsps.post(PREFIX + ep.QUOTE.path, json=load(fixture_name(ep.QUOTE.path)))
    pipeline = make_pipeline()
    pipeline.run(byma_snapshots_source(symbols=["GGAL"], panels=["leading-equity"], delay=0))
    assert query(tmp_path, "select count(*) from byma.quotes") == [(1,)]
    assert query(tmp_path, "select count(*) from byma.instruments") == [(3,)]
    tables = {t[0] for t in query(tmp_path, "select table_name from duckdb_tables()")}
    assert "panels" not in tables  # nothing traded, nothing appended


def test_byma_pipeline_through_api(client, rsps):
    FakeByma(rsps)
    params = {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0}
    pid = client.post(
        "/api/pipelines",
        json={"name": "byma", "source": "byma_candles", "dataset": "byma", "params": params},
    ).json()["id"]
    run = client.post(f"/api/pipelines/{pid}/run").json()
    run = client.get(f"/api/runs/{run['id']}").json()
    assert run["status"] == "success", run["error"]
    assert run["rows_loaded"] == 5
    tables = client.get("/api/data/tables").json()
    assert {"schema_name": "byma", "table_name": "candles", "row_count": 5} in tables


def test_cli_creates_pipeline_and_runs(rsps, tmp_path, monkeypatch):
    from app import db, warehouse
    from app.config import get_settings
    from scripts import load_byma

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    warehouse.close()
    try:
        FakeByma(rsps)
        argv = ["candles", "--symbols", "GGAL", "--since", "2026-09-01", "--resolution", "D"]
        assert load_byma.main(argv) == 0
        assert load_byma.main([*argv, "--full-refresh"]) == 0
        with warehouse.cursor() as cur:
            assert cur.execute("select count(*) from byma.candles").fetchall() == [(5,)]
    finally:
        warehouse.close()
        get_settings.cache_clear()
        db.get_engine.cache_clear()
