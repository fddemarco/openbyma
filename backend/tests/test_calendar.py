from datetime import UTC, datetime

import pytest
from sqlmodel import Session

from app import db, warehouse
from app.models import Pipeline, Run, RunStatus


def _seed_warehouse():
    with warehouse.cursor() as cur:
        cur.execute("CREATE SCHEMA byma")
        cur.execute(
            """
            CREATE TABLE byma.candles (symbol TEXT, settlement TEXT, resolution TEXT,
                trade_date DATE, close DOUBLE, volume BIGINT)
            """
        )
        cur.execute(
            """
            INSERT INTO byma.candles VALUES
              ('GGAL', '24HS', 'D', '2026-10-21', 100, 10),
              ('GGAL', '24HS', 'D', '2026-10-22', 110, 20),   -- +10 %
              ('YPFD', '24HS', 'D', '2026-10-21', 50, 5),
              ('YPFD', '24HS', 'D', '2026-10-22', 45, 100),   -- -10 %, most ARS turnover
              ('ILLQ', '24HS', 'D', '2026-10-22', 7, 0),      -- no trade: carried close
              ('GGALD', '24HS', 'D', '2026-10-22', 4, 1000000), -- USD: not in most_traded
              ('GGAL', '24HS', '5', '2026-10-23', 1, 1)        -- not daily: ignored
            """
        )
        cur.execute(
            "CREATE TABLE byma.index_candles (symbol TEXT, resolution TEXT, trade_date DATE, "
            "close DOUBLE)"
        )
        cur.execute(
            """
            INSERT INTO byma.index_candles VALUES
              ('M', 'D', '2026-10-16', 2800000), ('M', 'D', '2026-10-19', 0),
              ('M', 'D', '2026-10-21', 100000),  ('M', 'D', '2026-10-22', 102000)
            """
        )
        cur.execute("CREATE TABLE byma.instruments (symbol TEXT, settlement TEXT, currency TEXT)")
        cur.execute(
            "INSERT INTO byma.instruments VALUES ('GGAL','24HS','ARS'), ('YPFD','24HS','ARS'), "
            "('GGALD','24HS','USD')"
        )
        cur.execute("CREATE TABLE byma.panels (symbol TEXT, snapshot_at TIMESTAMPTZ)")
        cur.execute(
            """
            INSERT INTO byma.panels VALUES
              ('GGAL', '2026-10-22 14:00:00+00'), ('YPFD', '2026-10-22 14:00:00+00'),
              ('GGAL', '2026-10-22 15:00:00+00'),
              ('GGAL', '2026-10-23 02:30:00+00')  -- 23:30 on the 22nd in Buenos Aires
            """
        )
        cur.execute("CREATE TABLE byma.quotes (symbol TEXT, snapshot_at TIMESTAMPTZ)")
        cur.execute("INSERT INTO byma.quotes VALUES ('GGAL', '2026-10-22 15:00:00+00')")


def _seed_runs():
    with Session(db.get_engine()) as s:
        p = Pipeline(name="byma-candles", source="byma_candles")
        s.add(p)
        s.commit()
        s.refresh(p)
        at = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
        s.add_all(
            [
                Run(pipeline_id=p.id, status=RunStatus.success, started_at=at(2026, 10, 22, 21),
                    rows_loaded=10),
                Run(pipeline_id=p.id, status=RunStatus.failed, started_at=at(2026, 10, 22, 22)),
                # 01:00 UTC on the 23rd is still the 22nd in Buenos Aires
                Run(pipeline_id=p.id, status=RunStatus.success, started_at=at(2026, 10, 23, 1),
                    rows_loaded=5, warnings=["panel etf: all 3 row(s) are zero"]),
                Run(pipeline_id=p.id, status=RunStatus.success, started_at=at(2026, 10, 24, 12)),
            ]
        )  # fmt: skip
        s.commit()
        return p.id


@pytest.fixture
def seeded(client):
    _seed_warehouse()
    pid = _seed_runs()
    return client, pid


def _days(client, **params):
    r = client.get("/api/calendar", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    return body, {d["date"]: d for d in body["days"]}


def test_calendar_aggregates(seeded):
    client, _ = seeded
    body, days = _days(client, start="2026-10-16", end="2026-10-25")
    assert len(body["days"]) == 10 and body["dataset"] == "byma"

    d22 = days["2026-10-22"]
    assert d22["tickers"] == 4 and d22["traded"] == 3  # ILLQ had no volume
    assert d22["index_close"] == 102000 and d22["index_change"] == pytest.approx(0.02)
    assert d22["snapshots"] == 3  # 14:00, 15:00 (panels + quotes share it), 23:30 local
    assert (d22["runs"], d22["runs_failed"], d22["runs_with_warnings"]) == (3, 1, 1)
    assert d22["rows_loaded"] == 15

    assert days["2026-10-23"]["snapshots"] == 0 and days["2026-10-23"]["runs"] == 0
    assert days["2026-10-24"]["weekend"] and days["2026-10-24"]["runs"] == 1
    assert not days["2026-10-23"]["weekend"]

    # Zero index close is skipped; 2.8M -> 100k is a series break, not a -96 % day.
    assert days["2026-10-19"]["index_close"] is None
    assert days["2026-10-21"]["index_break"] is True
    assert days["2026-10-21"]["index_change"] is None
    assert days["2026-10-16"]["index_change"] is None  # first point: nothing to compare

    assert body["max_traded"] == 3
    s = body["summary"]
    assert s["first_date"] == "2026-10-21" and s["last_date"] == "2026-10-22"
    assert (s["trading_days"], s["tickers"], s["bars"], s["snapshots"]) == (2, 4, 6, 3)
    assert (s["runs"], s["runs_failed"], s["runs_with_warnings"]) == (4, 1, 1)
    assert s["last_run_at"].startswith("2026-10-24T12:00")


def test_index_change_uses_previous_point_outside_range(seeded):
    client, _ = seeded
    _, days = _days(client, start="2026-10-22", end="2026-10-22")
    assert days["2026-10-22"]["index_change"] == pytest.approx(0.02)


def test_empty_database(client):
    body, days = _days(client, start="2026-10-01", end="2026-10-07")
    assert len(days) == 7
    assert all(d["tickers"] == 0 and d["runs"] == 0 for d in days.values())
    assert days["2026-10-03"]["weekend"] and days["2026-10-04"]["weekend"]
    assert body["max_traded"] == 0
    s = body["summary"]
    assert s["first_date"] is None and s["last_run_at"] is None and s["trading_days"] == 0


def test_unknown_dataset_is_empty_not_an_error(seeded):
    client, _ = seeded
    body, days = _days(client, start="2026-10-22", end="2026-10-22", dataset="nope")
    assert days["2026-10-22"]["tickers"] == 0
    assert days["2026-10-22"]["runs"] == 3  # runs are not per dataset


def test_default_range_is_current_month(client, monkeypatch):
    from app.routers import calendar

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 2, 10, 12, tzinfo=tz)

    monkeypatch.setattr(calendar, "datetime", FakeDatetime)
    body, _ = _days(client)
    assert (body["start"], body["end"]) == ("2026-02-01", "2026-02-28")


@pytest.mark.parametrize(
    ("start", "end"), [("2026-12-05", "2026-12-31"), ("2028-02-01", "2028-02-29")]
)
def test_default_end_is_end_of_start_month(client, start, end):
    body, _ = _days(client, start=start)
    assert body["end"] == end


@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"start": "2026-10-10", "end": "2026-10-01"}, "end must be on or after start"),
        ({"start": "2025-01-01", "end": "2026-10-01"}, "Range too long"),
    ],
)
def test_invalid_ranges(client, params, detail):
    r = client.get("/api/calendar", params=params)
    assert r.status_code == 422 and detail in r.json()["detail"]


def test_day_detail(seeded):
    client, pid = seeded
    r = client.get("/api/calendar/2026-10-22", params={"top": 5})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["day"]["traded"] == 3
    assert [t["symbol"] for t in d["most_traded"]] == ["YPFD", "GGAL"]  # ARS only, by turnover
    assert d["most_traded"][0]["turnover"] == 4500 and d["most_traded"][0]["currency"] == "ARS"
    assert [(t["symbol"], round(t["change"], 3)) for t in d["gainers"]] == [("GGAL", 0.1)]
    assert [(t["symbol"], round(t["change"], 3)) for t in d["losers"]] == [("YPFD", -0.1)]
    assert [r["status"] for r in d["runs"]] == ["success", "failed", "success"]  # newest first
    assert d["runs"][0]["warnings"] == ["panel etf: all 3 row(s) are zero"]
    assert d["pipeline_names"] == {str(pid): "byma-candles"}


def test_day_detail_first_day_has_no_change_and_top_limits(seeded):
    client, _ = seeded
    d = client.get("/api/calendar/2026-10-21", params={"top": 1}).json()
    assert len(d["most_traded"]) == 1 and d["most_traded"][0]["change"] is None
    assert d["gainers"] == [] and d["losers"] == []


def test_day_detail_empty_day(client):
    d = client.get("/api/calendar/2026-10-25").json()
    assert d["day"]["weekend"] and d["most_traded"] == [] and d["runs"] == []
    assert client.get("/api/calendar/not-a-date").status_code == 422
    assert client.get("/api/calendar/2026-10-25", params={"top": 0}).status_code == 422
