from collections.abc import Iterator
from typing import Any

import fastapi
import pendulum
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import db, models, warehouse
from app.admin_api.routers import calendar

TODAY = pendulum.date(2026, 11, 30)  # a Monday


def seed_warehouse() -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute(
            "CREATE TABLE byma.candles (symbol TEXT, settlement TEXT, resolution TEXT, "
            "trade_date DATE, close DOUBLE, volume BIGINT)"
        )
        # Nov 2026: 10 tickers on every BYMA trading day of the month, except
        # the 4th (missing), the 5th (3 tickers: partial) and the 23rd (holiday).
        rows: list[str] = []
        for day in range(1, 30):
            date = pendulum.date(2026, 11, day)
            if date.day_of_week in (pendulum.SATURDAY, pendulum.SUNDAY) or day in (4, 23):
                continue
            count = 3 if day == 5 else 10
            rows += [
                f"('T{i}', '24HS', 'D', '{date}', {100 + day + i}, {10 * i})" for i in range(count)
            ]
        duck_cursor.execute("INSERT INTO byma.candles VALUES " + ", ".join(rows))
        duck_cursor.execute(
            "CREATE TABLE byma.instruments (symbol TEXT, settlement TEXT, currency TEXT)"
        )
        duck_cursor.execute("INSERT INTO byma.instruments VALUES ('T1', '24HS', 'ARS')")
        duck_cursor.execute("CREATE SCHEMA yahoo")
        duck_cursor.execute(
            "CREATE TABLE yahoo.candles (symbol TEXT, trade_date DATE, close DOUBLE, volume BIGINT)"
        )
        duck_cursor.execute(
            "INSERT INTO yahoo.candles VALUES ('AAPL', '2026-11-24', 190, 5), "
            "('MSFT', '2026-11-24', 390, 1), ('AAPL', '2026-11-25', 200, 5), "
            "('AAPL', '2026-11-27', 210, 5), ('MSFT', '2026-11-27', 400, 1)"
        )


def seed_runs() -> tuple[int, int]:
    with sqlmodel.Session(db.get_engine()) as session:
        candles = models.Pipeline(name="byma-candles", source="byma_candles", dataset="byma")
        other = models.Pipeline(name="demo", source="example")
        session.add(candles)
        session.add(other)
        session.commit()
        candles_id, other_id = models.require_id(candles), models.require_id(other)
        session.add(
            models.Run(
                pipeline_id=candles_id,
                status=models.RunStatus.partial,
                started_at=pendulum.datetime(2026, 11, 7, 15),
                trigger=models.RunTrigger.github,
            )
        )
        session.add(models.Run(pipeline_id=other_id, started_at=pendulum.datetime(2026, 11, 7)))
        session.commit()
    return candles_id, other_id


@pytest.fixture
def seeded(client: TestClient) -> Iterator[tuple[TestClient, int]]:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[calendar.get_today] = lambda: TODAY
    seed_warehouse()
    candles_id, _ = seed_runs()
    yield client, candles_id


def source_day(body: dict[str, Any], date: str, source: str) -> dict[str, Any]:
    day = next(d for d in body["days"] if d["date"] == date)
    return next(s for s in day["sources"] if s["source"] == source)


def test_statuses_per_day_and_source(seeded: tuple[TestClient, int]) -> None:
    client, _ = seeded
    body = client.get("/api/calendar", params={"start": "2026-11-01"}).json()
    assert (body["start"], body["end"]) == ("2026-11-01", "2026-11-30")
    assert source_day(body, "2026-11-03", "byma") == {
        "source": "byma",
        "status": "complete",
        "tickers": 10,
        "expected": 10,
        "holiday": None,
    }
    assert source_day(body, "2026-11-04", "byma")["status"] == "missing"
    assert source_day(body, "2026-11-05", "byma")["status"] == "partial"
    holiday = source_day(body, "2026-11-23", "byma")
    assert holiday["status"] == "closed" and holiday["holiday"]
    assert source_day(body, "2026-11-07", "byma")["status"] == "closed"  # Saturday
    assert source_day(body, "2026-11-30", "byma")["status"] == "pending"  # today
    # The 23rd is a trading day in New York; Thanksgiving (26th) is not.
    assert source_day(body, "2026-11-23", "yahoo")["status"] == "missing"
    assert source_day(body, "2026-11-26", "yahoo")["status"] == "closed"
    assert source_day(body, "2026-11-25", "yahoo")["status"] == "partial"  # 1 of 2
    assert source_day(body, "2026-11-27", "yahoo")["status"] == "complete"


def test_source_summaries(seeded: tuple[TestClient, int]) -> None:
    client, candles_id = seeded
    body = client.get("/api/calendar", params={"start": "2026-11-01"}).json()
    byma, yahoo = body["sources"]
    assert byma["pipeline_id"] == candles_id
    assert (byma["first_date"], byma["last_date"]) == ("2026-11-02", "2026-11-27")
    assert byma["counts"]["missing"] == 1 and byma["counts"]["partial"] == 1
    assert yahoo["pipeline_id"] is None
    assert yahoo["expected"] == 2


def test_runs_only_of_the_sources_pipelines(seeded: tuple[TestClient, int]) -> None:
    client, candles_id = seeded
    runs = client.get("/api/calendar", params={"start": "2026-11-01"}).json()["runs"]
    assert [(r["pipeline_id"], r["status"], r["trigger"], r["source"]) for r in runs] == [
        (candles_id, "partial", "github", "byma")
    ]
    assert runs[0]["pipeline_name"] == "byma-candles"


def test_empty_warehouse(client: TestClient) -> None:
    body = client.get("/api/calendar", params={"start": "2026-11-02", "end": "2026-11-02"}).json()
    assert [s["status"] for s in body["days"][0]["sources"]] in (
        ["missing", "missing"],
        ["pending", "pending"],
    )
    assert body["runs"] == []
    assert all(s["first_date"] is None for s in body["sources"])


@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"start": "2026-10-10", "end": "2026-10-01"}, "end must be on or after start"),
        ({"start": "2025-01-01", "end": "2026-10-01"}, "Range too long (max 400 days)"),
    ],
)
def test_invalid_ranges(client: TestClient, params: dict[str, Any], detail: str) -> None:
    response = client.get("/api/calendar", params=params)
    assert response.status_code == 422
    assert response.json()["detail"] == detail


def test_day_detail_per_source(seeded: tuple[TestClient, int]) -> None:
    client, _ = seeded
    byma = client.get("/api/calendar/2026-11-03", params={"top": 2}).json()
    assert byma["source"] == "byma"
    assert [t["symbol"] for t in byma["most_traded"]] == ["T9", "T8"]
    assert byma["gainers"][0]["change"] == pytest.approx(1 / 103)
    yahoo = client.get("/api/calendar/2026-11-27", params={"source": "yahoo"}).json()
    assert [t["symbol"] for t in yahoo["most_traded"]] == ["AAPL", "MSFT"]
    assert yahoo["gainers"][0]["symbol"] == "AAPL"
    assert yahoo["most_traded"][0]["currency"] is None
