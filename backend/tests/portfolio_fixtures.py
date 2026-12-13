"""A small warehouse for the holdings and strategies tests: Yahoo candles for SPY, AAPL and
TLT, BYMA candles for the AAPL CEDEAR (ratio 20) and GGAL, with the CCL going 1000 -> 1500."""

import fastapi
import pendulum
import polars as pl
import sqlmodel
from fastapi.testclient import TestClient

from app import db, models, warehouse
from app.user_api.routers import holdings as holdings_router
from app.user_api.routers import strategies as strategies_router
from app.user_api.routers import summary as summary_router

TODAY = pendulum.date(2026, 12, 8)
DAYS = 300


def trading_days() -> list[pendulum.Date]:
    days: list[pendulum.Date] = []
    day = TODAY.subtract(days=1)
    while len(days) < DAYS:
        if day.day_of_week not in (pendulum.SATURDAY, pendulum.SUNDAY):
            days.append(day)
        day = day.subtract(days=1)
    return list(reversed(days))


def ccl(index: int) -> float:
    return 1000 + 500 * index / (DAYS - 1)


def us_prices() -> dict[str, list[float]]:
    return {
        "SPY": [100 * 1.0005**i for i in range(DAYS)],
        "AAPL": [200 * 1.001**i for i in range(DAYS)],
        "TLT": [90 * 0.9995**i for i in range(DAYS)],
    }


def seed() -> None:
    days = trading_days()
    yahoo_rows = [
        (symbol, day, price, 5_000_000)
        for symbol, prices in us_prices().items()
        for day, price in zip(days, prices, strict=True)
    ]
    aapl = us_prices()["AAPL"]
    byma_rows = [
        *[("AAPL", day, "D", aapl[i] * ccl(i) / 20, 1000) for i, day in enumerate(days)],
        *[("GGAL", day, "D", 5000 * ccl(i) / 1000, 1000) for i, day in enumerate(days)],
    ]
    yahoo = pl.DataFrame(
        yahoo_rows, schema=["symbol", "trade_date", "close", "volume"], orient="row"
    )
    byma = pl.DataFrame(
        byma_rows,
        schema=["symbol", "trade_date", "resolution", "close", "volume"],
        orient="row",
    )
    fundamentals = pl.DataFrame(
        [
            ("AAPL", "Apple Inc.", "Technology", 300.0, 2.5, pendulum.date(2026, 12, 5)),
            ("SPY", "SPDR S&P 500", None, None, 1.2, pendulum.date(2026, 12, 5)),
        ],
        schema=[
            "symbol",
            "name",
            "sector",
            "analyst_target_price",
            "dividend_yield",
            "as_of",
        ],
        orient="row",
    )
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA IF NOT EXISTS yahoo")
        duck_cursor.execute("CREATE SCHEMA IF NOT EXISTS byma")
        for name, frame in (
            ("yahoo.candles", yahoo),
            ("byma.candles", byma),
            ("yahoo.fundamentals", fundamentals),
        ):
            duck_cursor.register("frame", frame)
            duck_cursor.execute(f"CREATE TABLE {name} AS SELECT * FROM frame")
            duck_cursor.unregister("frame")
    with sqlmodel.Session(db.get_engine()) as session:
        session.add(models.CedearMapping(byma_symbol="AAPL", us_symbol="AAPL", ratio=20))
        session.commit()


def prepare(client: TestClient) -> TestClient:
    seed()
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    for dependency in (
        holdings_router.get_today,
        strategies_router.get_today,
        summary_router.get_today,
    ):
        app.dependency_overrides[dependency] = lambda: TODAY
    return client
