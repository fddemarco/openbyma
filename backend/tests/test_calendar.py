from typing import Any

import pendulum
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from app import db, warehouse
from app.market import MarketCalendar
from app.models import Pipeline, Run, RunStatus, require_id
from app.routers.calendar import get_market


def _seed_warehouse() -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute(
            """
            CREATE TABLE byma.candles (symbol TEXT, settlement TEXT, resolution TEXT,
                trade_date DATE, close DOUBLE, volume BIGINT)
            """
        )
        duck_cursor.execute(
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
        duck_cursor.execute(
            "CREATE TABLE byma.index_candles (symbol TEXT, resolution TEXT, trade_date DATE, "
            "close DOUBLE)"
        )
        duck_cursor.execute(
            """
            INSERT INTO byma.index_candles VALUES
              ('M', 'D', '2026-10-16', 2800000), ('M', 'D', '2026-10-19', 0),
              ('M', 'D', '2026-10-21', 100000),  ('M', 'D', '2026-10-22', 102000)
            """
        )
        duck_cursor.execute(
            "CREATE TABLE byma.instruments (symbol TEXT, settlement TEXT, currency TEXT)"
        )
        duck_cursor.execute(
            "INSERT INTO byma.instruments VALUES ('GGAL','24HS','ARS'), ('YPFD','24HS','ARS'), "
            "('GGALD','24HS','USD')"
        )
        duck_cursor.execute("CREATE TABLE byma.panels (symbol TEXT, snapshot_at TIMESTAMPTZ)")
        duck_cursor.execute(
            """
            INSERT INTO byma.panels VALUES
              ('GGAL', '2026-10-22 14:00:00+00'), ('YPFD', '2026-10-22 14:00:00+00'),
              ('GGAL', '2026-10-22 15:00:00+00'),
              ('GGAL', '2026-10-23 02:30:00+00')  -- 23:30 on the 22nd in Buenos Aires
            """
        )
        duck_cursor.execute("CREATE TABLE byma.quotes (symbol TEXT, snapshot_at TIMESTAMPTZ)")
        duck_cursor.execute("INSERT INTO byma.quotes VALUES ('GGAL', '2026-10-22 15:00:00+00')")


def _seed_runs() -> int:
    with Session(db.get_engine()) as session:
        pipeline = Pipeline(name="byma-candles", source="byma_candles")
        session.add(pipeline)
        session.commit()
        session.refresh(pipeline)
        pipeline_id = require_id(pipeline)
        session.add_all(
            [
                Run(
                    pipeline_id=pipeline_id,
                    status=RunStatus.success,
                    started_at=pendulum.datetime(2026, 10, 22, 21),
                    rows_loaded=10,
                ),
                Run(
                    pipeline_id=pipeline_id,
                    status=RunStatus.failed,
                    started_at=pendulum.datetime(2026, 10, 22, 22),
                ),
                # 01:00 UTC on the 23rd is still the 22nd in Buenos Aires.
                Run(
                    pipeline_id=pipeline_id,
                    status=RunStatus.success,
                    started_at=pendulum.datetime(2026, 10, 23, 1),
                    rows_loaded=5,
                    warnings=["panel etf: all 3 row(s) are zero"],
                ),
                Run(
                    pipeline_id=pipeline_id,
                    status=RunStatus.success,
                    started_at=pendulum.datetime(2026, 10, 24, 12),
                ),
            ]
        )
        session.commit()
        return pipeline_id


@pytest.fixture
def seeded(client: TestClient) -> tuple[TestClient, int]:
    _seed_warehouse()
    pipeline_id = _seed_runs()
    return client, pipeline_id


def _calendar_days(
    client: TestClient, **params: Any
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    response = client.get("/api/calendar", params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    return body, {day["date"]: day for day in body["days"]}


def test_calendar_aggregates(seeded: tuple[TestClient, int]) -> None:
    client, _ = seeded
    body, days = _calendar_days(client, start="2026-10-16", end="2026-10-25")
    assert len(body["days"]) == 10 and body["dataset"] == "byma"

    oct22 = days["2026-10-22"]
    assert oct22["tickers"] == 4 and oct22["traded"] == 3  # ILLQ had no volume
    assert oct22["index_close"] == 102000 and oct22["index_change"] == pytest.approx(0.02)
    assert oct22["snapshots"] == 3  # 14:00, 15:00 (panels + quotes share it), 23:30 local
    assert (oct22["runs"], oct22["runs_failed"], oct22["runs_with_warnings"]) == (3, 1, 1)
    assert oct22["rows_loaded"] == 15

    assert days["2026-10-23"]["snapshots"] == 0 and days["2026-10-23"]["runs"] == 0
    assert days["2026-10-24"]["weekend"] and days["2026-10-24"]["runs"] == 1
    assert not days["2026-10-23"]["weekend"]

    # Zero index close is skipped; 2.8M -> 100k is a series break, not a -96 % day.
    assert days["2026-10-19"]["index_close"] is None
    assert days["2026-10-21"]["index_break"] is True
    assert days["2026-10-21"]["index_change"] is None
    assert days["2026-10-16"]["index_change"] is None

    assert body["max_traded"] == 3
    summary = body["summary"]
    assert summary["first_date"] == "2026-10-21" and summary["last_date"] == "2026-10-22"
    assert (summary["trading_days"], summary["tickers"], summary["bars"]) == (2, 4, 6)
    assert summary["snapshots"] == 3
    assert (summary["runs"], summary["runs_failed"], summary["runs_with_warnings"]) == (4, 1, 1)
    assert summary["last_run_at"].startswith("2026-10-24T12:00")


def test_index_change_uses_previous_point_outside_range(seeded: tuple[TestClient, int]) -> None:
    client, _ = seeded
    _, days = _calendar_days(client, start="2026-10-22", end="2026-10-22")
    assert days["2026-10-22"]["index_change"] == pytest.approx(0.02)


def test_empty_database(client: TestClient) -> None:
    body, days = _calendar_days(client, start="2026-10-01", end="2026-10-07")
    assert len(days) == 7
    assert all(day["tickers"] == 0 and day["runs"] == 0 for day in days.values())
    assert days["2026-10-03"]["weekend"] and days["2026-10-04"]["weekend"]
    assert body["max_traded"] == 0
    summary = body["summary"]
    assert (
        summary["first_date"] is None
        and summary["last_run_at"] is None
        and summary["trading_days"] == 0
    )


def test_unknown_dataset_is_empty_not_an_error(seeded: tuple[TestClient, int]) -> None:
    client, _ = seeded
    body, days = _calendar_days(client, start="2026-10-22", end="2026-10-22", dataset="nope")
    assert days["2026-10-22"]["tickers"] == 0
    assert days["2026-10-22"]["runs"] == 3  # runs are not per dataset


def test_default_range_is_current_month(client: TestClient) -> None:
    february = MarketCalendar(clock=lambda: pendulum.datetime(2026, 2, 10, 15))
    api = client.app
    assert isinstance(api, FastAPI)
    api.dependency_overrides[get_market] = lambda: february
    body, _ = _calendar_days(client)
    assert (body["start"], body["end"]) == ("2026-02-01", "2026-02-28")


@pytest.mark.parametrize(
    ("start", "end"), [("2026-12-05", "2026-12-31"), ("2028-02-01", "2028-02-29")]
)
def test_default_end_is_end_of_start_month(client: TestClient, start: str, end: str) -> None:
    body, _ = _calendar_days(client, start=start)
    assert body["end"] == end


@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"start": "2026-10-10", "end": "2026-10-01"}, "end must be on or after start"),
        ({"start": "2025-01-01", "end": "2026-10-01"}, "Range too long"),
    ],
)
def test_invalid_ranges(client: TestClient, params: dict[str, Any], detail: str) -> None:
    response = client.get("/api/calendar", params=params)
    assert response.status_code == 422 and detail in response.json()["detail"]


def test_day_detail(seeded: tuple[TestClient, int]) -> None:
    client, pipeline_id = seeded
    response = client.get("/api/calendar/2026-10-22", params={"top": 5})
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["day"]["traded"] == 3
    assert [t["symbol"] for t in detail["most_traded"]] == ["YPFD", "GGAL"]  # ARS only, by turnover
    assert (
        detail["most_traded"][0]["turnover"] == 4500
        and detail["most_traded"][0]["currency"] == "ARS"
    )
    assert [(t["symbol"], round(t["change"], 3)) for t in detail["gainers"]] == [("GGAL", 0.1)]
    assert [(t["symbol"], round(t["change"], 3)) for t in detail["losers"]] == [("YPFD", -0.1)]
    assert [run["status"] for run in detail["runs"]] == [
        "success",
        "failed",
        "success",
    ]  # newest first
    assert detail["runs"][0]["warnings"] == ["panel etf: all 3 row(s) are zero"]
    assert detail["pipeline_names"] == {str(pipeline_id): "byma-candles"}


def test_day_detail_first_day_has_no_change_and_top_limits(seeded: tuple[TestClient, int]) -> None:
    client, _ = seeded
    detail = client.get("/api/calendar/2026-10-21", params={"top": 1}).json()
    assert len(detail["most_traded"]) == 1 and detail["most_traded"][0]["change"] is None
    assert detail["gainers"] == [] and detail["losers"] == []


def test_day_detail_empty_day(client: TestClient) -> None:
    detail = client.get("/api/calendar/2026-10-25").json()
    assert detail["day"]["weekend"] and detail["most_traded"] == [] and detail["runs"] == []
    assert client.get("/api/calendar/not-a-date").status_code == 422
    assert client.get("/api/calendar/2026-10-25", params={"top": 0}).status_code == 422
