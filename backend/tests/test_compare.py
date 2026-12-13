import datetime
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import fastapi
import numpy as np
import pendulum
import polars as pl
import pytest
from fastapi import testclient

from app import compare, warehouse
from app.user_api.routers import compare as compare_router
from tests import app_runner, pipeline_helpers

TODAY = pendulum.date(2026, 12, 10)
PANEL_TODAY = pendulum.date(2026, 9, 22)


def pin_today(client: testclient.TestClient, today: pendulum.Date) -> None:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[compare_router.get_today] = lambda: today


def seed(client: testclient.TestClient) -> None:
    """Three days of GGAL (pesos), GGALD (MEP dollars) and AAPL (a CEDEAR), a MEP rate on
    two of them, and Yahoo fundamentals for the CEDEAR's US share and GGAL.BA."""
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA marts")
        duck_cursor.execute(
            "CREATE TABLE marts.daily_returns "
            "(symbol TEXT, settlement TEXT, trade_date DATE, close DOUBLE)"
        )
        duck_cursor.execute(
            """
            INSERT INTO marts.daily_returns VALUES
              ('GGAL', '24HS', '2026-12-01', 1000), ('GGAL', '24HS', '2026-12-02', 1100),
              ('GGAL', '24HS', '2026-12-03', 1210),
              ('GGALD', '24HS', '2026-12-02', 1.0), ('GGALD', '24HS', '2026-12-03', 1.1),
              ('AAPL', '24HS', '2026-12-01', 15000), ('AAPL', '24HS', '2026-12-03', 15000),
              ('GGAL', 'CI', '2026-12-03', 999)
            """
        )
        duck_cursor.execute("CREATE TABLE marts.dollar_rates (trade_date DATE, mep DOUBLE)")
        duck_cursor.execute(
            "INSERT INTO marts.dollar_rates VALUES ('2026-12-02', 1000), ('2026-12-03', 1100)"
        )
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute(
            "CREATE TABLE byma.instruments "
            "(symbol TEXT, settlement TEXT, panel TEXT, currency TEXT)"
        )
        duck_cursor.execute(
            """
            INSERT INTO byma.instruments VALUES
              ('GGAL', '24HS', 'leading-equity', 'ARS'), ('GGALD', '24HS', 'leading-equity', 'USD'),
              ('AAPL', '24HS', 'cedears', 'ARS')
            """
        )
        duck_cursor.execute("CREATE SCHEMA yahoo")
        duck_cursor.execute(
            "CREATE TABLE yahoo.fundamentals (symbol TEXT, as_of DATE, name TEXT, "
            "currency TEXT, trailing_pe DOUBLE, dividend_yield DOUBLE)"
        )
        duck_cursor.execute(
            """
            INSERT INTO yahoo.fundamentals VALUES
              ('AAPL', '2026-11-01', 'Apple (old)', 'USD', 30, 0.5),
              ('AAPL', '2026-12-01', 'Apple Inc.', 'USD', 32, 0.4),
              ('GGAL.BA', '2026-12-01', 'Grupo Financiero Galicia', 'ARS', 6, NULL)
            """
        )
    body = {"us_symbol": "AAPL", "ratio": 20, "ratio_estimated": False}
    client.put("/api/cedears/mapping/AAPL", json=body)
    pin_today(client, TODAY)


def lines(body: Any) -> dict[str, list[tuple[str, float]]]:
    return {
        line["symbol"]: [
            (point["trade_date"], round(point["value"], 6)) for point in line["points"]
        ]
        for line in body["prices"]
    }


def test_prices_are_rebased_on_the_first_shared_day(client: testclient.TestClient) -> None:
    seed(client)
    body = client.get("/api/compare", params={"symbols": ["ggal", "AAPL", "NOPE"]}).json()
    assert body["symbols"] == ["GGAL", "AAPL", "NOPE"]
    assert body["missing"] == ["NOPE"]
    assert body["start"] == "2026-12-01"
    assert [line["symbol"] for line in body["prices"]] == ["GGAL", "AAPL"]
    assert lines(body) == {
        "GGAL": [("2026-12-01", 100.0), ("2026-12-02", 110.0), ("2026-12-03", 121.0)],
        "AAPL": [("2026-12-01", 100.0), ("2026-12-03", 100.0)],
    }
    (cell,) = body["correlations"]
    assert (cell["first"], cell["second"]) == ("GGAL", "AAPL")
    assert cell["observations"] == 1  # one return between the two shared days
    assert cell["correlation"] is None


def test_dollar_prices_convert_peso_lines_at_the_mep(client: testclient.TestClient) -> None:
    seed(client)
    body = client.get(
        "/api/compare", params={"symbols": ["GGAL", "GGALD"], "currency": "USD"}
    ).json()
    # GGAL has no MEP on 12-01, so both start on 12-02; in dollars both lines are 1.0 -> 1.1.
    assert body["start"] == "2026-12-02"
    assert lines(body) == {
        "GGAL": [("2026-12-02", 100.0), ("2026-12-03", 100.0)],
        "GGALD": [("2026-12-02", 100.0), ("2026-12-03", 110.0)],
    }
    assert not body["usd_unavailable"]
    long_ago = client.get(
        "/api/compare", params={"symbols": ["GGAL"], "currency": "USD", "days": 20}
    )
    assert long_ago.json()["usd_unavailable"] is False
    pesos = client.get("/api/compare", params={"symbols": ["GGALD"], "currency": "ARS"}).json()
    assert lines(pesos)["GGALD"] == [("2026-12-02", 100.0), ("2026-12-03", 121.0)]


def test_fundamentals_come_from_the_us_share_or_the_buenos_aires_listing(
    client: testclient.TestClient,
) -> None:
    seed(client)
    body = client.get("/api/compare", params={"symbols": ["AAPL", "GGAL", "GGALD"]}).json()
    snapshots = {row["symbol"]: row for row in body["fundamentals"]}
    assert list(snapshots) == ["AAPL", "GGAL"]
    assert snapshots["AAPL"]["source_symbol"] == "AAPL"
    assert snapshots["AAPL"]["as_of"] == "2026-12-01"
    assert snapshots["AAPL"]["name"] == "Apple Inc."
    assert snapshots["GGAL"]["source_symbol"] == "GGAL.BA"
    values = {item["key"]: item["value"] for item in snapshots["GGAL"]["values"]}
    assert values["trailing_pe"] == 6
    assert values["dividend_yield"] is None
    assert values["return_on_equity"] is None  # a column dlt never created
    assert [metric["key"] for metric in body["fundamental_metrics"]][:2] == [
        "market_cap",
        "trailing_pe",
    ]


def test_symbols_are_validated(client: testclient.TestClient) -> None:
    seed(client)
    too_many = ["A", "B", "C", "D", "E", "F", "G"]
    assert client.get("/api/compare", params={"symbols": too_many}).status_code == 422
    assert client.get("/api/compare", params={"symbols": [" "]}).status_code == 422
    response = client.get("/api/compare/pair", params={"first": "GGAL", "second": "ggal"})
    assert response.status_code == 422


def test_empty_warehouse(client: testclient.TestClient) -> None:
    pin_today(client, TODAY)
    body = client.get("/api/compare", params={"symbols": ["GGAL"]}).json()
    assert body["prices"] == [] and body["missing"] == ["GGAL"] and body["start"] is None
    assert body["latest"] == [] and body["fundamentals"] == []
    assert client.get("/api/compare", params={"symbols": ["GGAL"], "currency": "USD"}).json()[
        "usd_unavailable"
    ]
    indicator = client.get(
        "/api/compare/indicator", params={"symbols": ["GGAL"], "column": "rsi_14"}
    ).json()
    assert indicator == {"column": "rsi_14", "lines": []}
    pair = client.get("/api/compare/pair", params={"first": "GGAL", "second": "BMA"}).json()
    assert pair["points"] == [] and pair["stats"]["observations"] == 0


@pytest.fixture
def panel(snapshots: app_runner.Snapshots, tmp_path: Path) -> Iterator[testclient.TestClient]:
    with snapshots.client(
        "panel-indicators", pipeline_helpers.build_panel_indicators, tmp_path
    ) as client:
        pin_today(client, PANEL_TODAY)
        yield client


def test_indicator_lines_for_every_ticker(panel: testclient.TestClient) -> None:
    body = panel.get(
        "/api/compare/indicator",
        params={"symbols": ["BMA", "GGAL"], "column": "rsi_14", "days": 60},
    ).json()
    assert body["column"] == "rsi_14"
    assert [line["symbol"] for line in body["lines"]] == ["BMA", "GGAL"]
    for line in body["lines"]:
        dates = [point["trade_date"] for point in line["points"]]
        assert dates == sorted(set(dates))
        assert dates[0] >= "2026-07-24"
        assert all(0 <= point["value"] <= 100 for point in line["points"])


def test_price_unit_indicators_are_refused(panel: testclient.TestClient) -> None:
    for column in ("sma_20", "macd", "trend_regime", "not_a_column"):
        response = panel.get(
            "/api/compare/indicator", params={"symbols": ["BMA"], "column": column}
        )
        assert response.status_code == 422, column


def test_comparison_of_the_panel(panel: testclient.TestClient) -> None:
    body = panel.get("/api/compare", params={"symbols": ["GGAL", "BMA", "ALUA"]}).json()
    assert [bar["symbol"] for bar in body["latest"]] == ["GGAL", "BMA", "ALUA"]
    assert {bar["trade_date"] for bar in body["latest"]} == {"2026-09-22"}
    assert [(cell["first"], cell["second"]) for cell in body["correlations"]] == [
        ("GGAL", "BMA"),
        ("GGAL", "ALUA"),
        ("BMA", "ALUA"),
    ]
    for cell in body["correlations"]:
        assert -1 <= cell["correlation"] <= 1
        assert cell["observations"] == pipeline_helpers.PANEL_BARS - 1
    assert "rsi_14" in body["comparable_columns"]
    assert "sma_20" not in body["comparable_columns"]
    assert all(line["points"][0]["value"] == 100 for line in body["prices"])


def test_pair_of_the_panel(panel: testclient.TestClient) -> None:
    body = panel.get(
        "/api/compare/pair", params={"first": "GGAL", "second": "BMA", "window": 20}
    ).json()
    points = body["points"]
    assert len(points) == pipeline_helpers.PANEL_BARS == body["stats"]["observations"]
    assert points[0]["first"] == points[0]["second"] == 100
    assert points[0]["ratio_mean"] is None and points[19]["ratio_mean"] is not None
    last = points[-1]
    assert last["ratio"] == pytest.approx(body["stats"]["ratio"])
    assert last["zscore"] == pytest.approx(body["stats"]["zscore"])
    assert last["ratio_lower"] < last["ratio_mean"] < last["ratio_upper"]
    assert 0 <= body["stats"]["cointegration_pvalue"] <= 1


def random_walk(rng: np.random.Generator, count: int) -> np.ndarray:
    return 100 * np.exp(np.cumsum(rng.normal(0, 0.02, count)))


def frame(first: np.ndarray, second: np.ndarray) -> pl.DataFrame:
    start = datetime.date(2026, 1, 1)
    return pl.DataFrame(
        {
            "trade_date": [start + datetime.timedelta(days=day) for day in range(len(first))],
            "first": first,
            "second": second,
        }
    )


def test_cointegrated_pair_is_detected() -> None:
    rng = np.random.default_rng(7)
    second = random_walk(rng, 300)
    # log first = 0.8 log second + 0.5 + a mean-reverting AR(1) residual (phi 0.8).
    residual = np.zeros(300)
    for day in range(1, 300):
        residual[day] = 0.8 * residual[day - 1] + rng.normal(0, 0.01)
    first = np.exp(0.8 * np.log(second) + 0.5 + residual)
    stats, points = compare.analyse(frame(first, second), 60)
    assert stats.hedge_ratio == pytest.approx(0.8, abs=0.05)
    assert stats.cointegration_pvalue is not None and stats.cointegration_pvalue < 0.01
    # The AR(1) half-life of phi 0.8 is ln 2 / -ln 0.8, about 3.1 bars.
    assert stats.half_life == pytest.approx(3.1, abs=1.5)
    assert points[-1].spread == pytest.approx(
        np.log(first[-1]) - stats.hedge_ratio * np.log(second[-1]) - (stats.intercept or 0)
    )


def test_independent_walks_are_not_cointegrated() -> None:
    rng = np.random.default_rng(3)
    stats, _ = compare.analyse(frame(random_walk(rng, 300), random_walk(rng, 300)), 60)
    assert stats.cointegration_pvalue is not None and stats.cointegration_pvalue > 0.05
    assert stats.correlation is not None and abs(stats.correlation) < 0.2


def test_ratio_statistics_on_a_known_series() -> None:
    second = np.full(6, 10.0)
    first = np.array([10.0, 12.0, 10.0, 12.0, 10.0, 15.0])
    stats, points = compare.analyse(frame(first, second), 5)
    # The last 5 ratios are 1.2, 1.0, 1.2, 1.0, 1.5.
    mean = (1.2 + 1.0 + 1.2 + 1.0 + 1.5) / 5
    deviation = float(np.std([1.2, 1.0, 1.2, 1.0, 1.5], ddof=1))
    assert points[-1].ratio == pytest.approx(1.5)
    assert points[-1].ratio_mean == pytest.approx(mean)
    assert points[-1].ratio_upper == pytest.approx(mean + 2 * deviation)
    assert points[-1].zscore == pytest.approx((1.5 - mean) / deviation)
    assert points[-1].gap == pytest.approx(1.5 / mean - 1)
    assert stats.relative_strength_20 is None  # fewer than 21 days
    # Gaps exist on the last two days: 1.0 against 1.08 (the first five), and 1.5.
    assert stats.typical_gap == pytest.approx((abs(1.0 / 1.08 - 1) + abs(1.5 / mean - 1)) / 2)
    # A constant second ticker has no variance: no beta, no correlation, no fits.
    assert stats.beta is None and stats.correlation is None
    assert stats.hedge_ratio is None and stats.cointegration_pvalue is None


def test_relative_strength_is_the_change_of_the_ratio() -> None:
    first = np.linspace(100, 160, 61)
    second = np.full(61, 50.0)
    stats, _ = compare.analyse(frame(first, second), 20)
    assert stats.relative_strength_60 == pytest.approx(160 / 100 - 1)
    assert stats.relative_strength_20 == pytest.approx(160 / first[-21] - 1)


def test_empty_pair() -> None:
    stats, points = compare.analyse(frame(np.array([]), np.array([])), 20)
    assert points == [] and stats.observations == 0
