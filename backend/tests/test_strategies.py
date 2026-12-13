from typing import Any

import numpy as np
import pendulum
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import db, strategies, warehouse
from tests import app_runner, portfolio_fixtures


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    return portfolio_fixtures.prepare(client)


def custom(**fields: object) -> dict[str, Any]:
    return {
        "key": "spy-tlt",
        "name": "SPY and TLT",
        "universe": "custom",
        "assets": [{"symbol": "spy", "weight": 0.6}, {"symbol": "TLT", "weight": 0.4}],
        **fields,
    }


def test_predefined_strategies_are_named_and_explained(client: TestClient) -> None:
    listed = client.get("/api/strategies").json()
    keys = [item["strategy"]["key"] for item in listed]
    assert keys == [
        "buy-and-hold",
        "calendar-rebalance",
        "band-rebalance",
        "equal-weight-capped",
        "trend-filter-200",
        "inverse-volatility",
        "hierarchical-risk-parity",
        "volatility-target-12",
        "dual-momentum",
        "core-satellite-blend",
    ]
    for item in listed:
        assert item["strategy"]["builtin"] and item["strategy"]["evidence"]
        assert item["strategy"]["references"] and len(item["steps"]) >= 3
    trend = client.get("/api/strategies/trend-filter-200").json()
    assert any("200-day average" in step for step in trend["steps"])
    assert trend["strategy"]["strength"] == "speculative"
    assert client.get("/api/strategies/nope").status_code == 404


def test_custom_strategies_crud(client: TestClient) -> None:
    created = client.post("/api/strategies", json=custom())
    assert created.status_code == 201, created.text
    assert created.json()["strategy"]["assets"][0]["symbol"] == "SPY"
    assert not created.json()["strategy"]["builtin"]
    assert client.post("/api/strategies", json=custom()).status_code == 409
    assert client.post("/api/strategies", json=custom(key="buy-and-hold")).status_code == 409
    assert client.post("/api/strategies", json=custom(key="Bad key!")).status_code == 422
    assert client.post("/api/strategies", json=custom(assets=[])).status_code == 422
    changed = client.put("/api/strategies/spy-tlt", json=custom(name="Sixty forty"))
    assert changed.json()["strategy"]["name"] == "Sixty forty"
    assert (
        client.put("/api/strategies/buy-and-hold", json=custom(key="buy-and-hold")).status_code
        == 409
    )
    assert client.put("/api/strategies/spy-tlt", json=custom(key="other")).status_code == 422
    assert len(client.get("/api/strategies").json()) == 11
    assert client.delete("/api/strategies/buy-and-hold").status_code == 409
    assert client.delete("/api/strategies/spy-tlt").status_code == 204
    assert client.delete("/api/strategies/spy-tlt").status_code == 404


def test_backtest_of_a_custom_mix(seeded: TestClient) -> None:
    seeded.post("/api/strategies", json=custom(rebalance="never", cost_rate=0))
    result = seeded.get("/api/strategies/spy-tlt/backtest", params={"years": 1}).json()
    assert result["status"] == "ok"
    days = portfolio_fixtures.trading_days()
    start = days.index(pendulum.Date.fromisoformat(result["start"]))
    span = len(days) - 1 - start
    expected = 0.6 * 1.0005**span + 0.4 * 0.9995**span - 1
    assert result["metrics"]["total_return"] == pytest.approx(expected)
    assert result["metrics"]["rebalances"] == 0
    assert result["equity"][0]["value"] == 1
    assert result["end"] == days[-1].isoformat()


def test_no_result_instead_of_an_error(seeded: TestClient) -> None:
    result = seeded.get("/api/strategies/buy-and-hold/backtest").json()
    assert result["status"] == "no_result" and "No holdings" in result["reason"]
    seeded.post(
        "/api/strategies",
        json=custom(key="ghost", assets=[{"symbol": "NOPE", "weight": 1}]),
    )
    ghost = seeded.get("/api/strategies/ghost/backtest").json()
    assert ghost["status"] == "no_result"
    assert ghost["excluded"] == ["NOPE: no Yahoo prices loaded"]
    seeded.post(
        "/api/strategies",
        json=custom(
            key="partial",
            assets=[{"symbol": "NOPE", "weight": 0.5}, {"symbol": "SPY", "weight": 0.5}],
        ),
    )
    partial = seeded.get("/api/strategies/partial/backtest").json()
    assert partial["status"] == "ok" and partial["weights"] == [{"symbol": "SPY", "weight": 1.0}]


def test_compare_replays_the_holdings(seeded: TestClient) -> None:
    for symbol, kind, quantity in (("AAPL", "byma", 100), ("SPY", "us", 50), ("GGAL", "byma", 10)):
        seeded.post(
            "/api/holdings",
            json={"symbol": symbol, "kind": kind, "sleeve": "cedears", "quantity": quantity},
        )
    seeded.post(
        "/api/holdings",
        json={
            "symbol": "USD",
            "kind": "cash",
            "sleeve": "cash",
            "quantity": 1000,
            "currency": "USD",
        },
    )
    comparison = seeded.get("/api/strategies/compare", params={"years": 1}).json()
    assert comparison["benchmark"]["status"] == "ok"
    results = {result["key"]: result for result in comparison["results"]}
    assert len(results) == 10
    assert all(
        result["status"] == "ok" for key, result in results.items() if key != "dual-momentum"
    )
    hold = results["buy-and-hold"]
    assert {weight["symbol"] for weight in hold["weights"]} == {"AAPL", "SPY", "CASH"}
    assert any("GGAL" in reason for reason in hold["excluded"])
    assert hold["metrics"]["rebalances"] == 0
    assert results["calendar-rebalance"]["metrics"]["rebalances"] >= 1
    capped = results["equal-weight-capped"]["weights"]
    assert all(weight["weight"] <= 0.25 + 1e-9 for weight in capped if weight["symbol"] != "CASH")


def test_summary_compares_the_strategies(seeded: TestClient) -> None:
    spec = seeded.get("/api/summary/template").json()
    body = seeded.post("/api/summary/preview", json=spec).json()
    (section,) = [s for s in body["summary"]["sections"] if s["kind"] == "strategies"]
    assert len(section["backtests"]) == 8
    assert section["notes"][0].startswith("No strategy could be replayed")
    assert "No result" in body["rendered"]["html"]


def test_trend_filter_moves_a_falling_asset_to_cash(client: TestClient) -> None:
    days = portfolio_fixtures.trading_days()
    prices = [
        100 * 1.001**i if i < 200 else 100 * 1.001**200 * 0.99 ** (i - 200)
        for i in range(len(days))
    ]
    import polars as pl

    frame = pl.DataFrame({"symbol": ["FALL"] * len(days), "trade_date": days, "close": prices})
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA yahoo")
        duck_cursor.register("frame", frame)
        duck_cursor.execute("CREATE TABLE yahoo.candles AS SELECT * FROM frame")
        duck_cursor.unregister("frame")
    backtester = strategies.Backtester(warehouse.get_warehouse(), portfolio_fixtures.TODAY)
    targets = strategies.Targets(weights={"FALL": 1.0})
    base = strategies.InvestmentStrategy(
        key="hold",
        name="Hold",
        universe="custom",
        assets=[{"symbol": "FALL", "weight": 1}],
        cost_rate=0,
    )
    filtered = base.model_copy(
        update={
            "key": "trend",
            "trend_window": 50,
            "rebalance": strategies.Rebalance.calendar,
            "rebalance_months": list(range(1, 13)),
        }
    )
    held = backtester.run(base, targets, years=1)
    moved = backtester.run(filtered, targets, years=1)
    assert held.metrics is not None and moved.metrics is not None
    assert moved.metrics.total_return > held.metrics.total_return
    assert moved.metrics.max_drawdown > held.metrics.max_drawdown


def test_cap_weights_spreads_the_excess() -> None:
    weights, cash = strategies.cap_weights(np.array([0.7, 0.2, 0.1]), 0.0, 0.5)
    assert weights.tolist() == pytest.approx([0.5, 0.2 + 0.2 * 2 / 3, 0.1 + 0.2 / 3])
    assert cash == 0
    weights, cash = strategies.cap_weights(np.array([0.5, 0.5]), 0.0, 0.25)
    assert weights.tolist() == [0.25, 0.25] and cash == pytest.approx(0.5)


def test_band_rebalance_trades_only_past_the_band(seeded: TestClient) -> None:
    wide = custom(key="wide", rebalance="band", band=0.5)
    tight = custom(key="tight", rebalance="band", band=0.001)
    for strategy in (wide, tight):
        seeded.post("/api/strategies", json=strategy)
    wide_result = seeded.get("/api/strategies/wide/backtest").json()
    tight_result = seeded.get("/api/strategies/tight/backtest").json()
    assert wide_result["metrics"]["rebalances"] == 0
    assert tight_result["metrics"]["rebalances"] > 3
    assert tight_result["metrics"]["costs"] > 0


def test_preview_backtests_without_saving(seeded: TestClient) -> None:
    result = seeded.post("/api/strategies/preview", json=custom(key="draft")).json()
    assert result["status"] == "ok"
    assert seeded.get("/api/strategies/draft").status_code == 404


def test_monthly_checks_are_described_as_every_month(client: TestClient) -> None:
    steps = client.get("/api/strategies/trend-filter-200").json()["steps"]
    assert any("first trading day of every month" in step for step in steps)


def test_holdings_strategy_incubates_the_holdings_of_its_start_day(seeded: TestClient) -> None:
    seeded.post(
        "/api/holdings",
        json={"symbol": "SPY", "kind": "us", "sleeve": "cedears", "quantity": 50},
    )
    for key, universe in (("mine", "holdings"), ("spy-only", "custom")):
        response = seeded.post(
            "/api/strategies",
            json=custom(
                key=key,
                name=key,
                universe=universe,
                assets=[{"symbol": "SPY", "weight": 1}] if universe == "custom" else [],
            ),
        )
        assert response.status_code == 201, response.text
    start = portfolio_fixtures.trading_days()[-60]
    with sqlmodel.Session(db.get_engine()) as session:
        incubations = strategies.IncubationStore(session, app_runner.local_user_id())
        assert set(incubations.weights()) == {"mine"}
        assert list(incubations.weights()["mine"]) == ["SPY"]
        for key in ("mine", "spy-only"):
            row = incubations.row(key)
            assert row is not None
            row.started_on = start
            session.add(row)
        session.commit()
    # Buying AAPL after the start must not change the live track of the start day's holdings.
    seeded.post(
        "/api/holdings",
        json={"symbol": "AAPL", "kind": "us", "sleeve": "cedears", "quantity": 500},
    )
    mine = seeded.get("/api/strategies/mine/incubation").json()
    spy_only = seeded.get("/api/strategies/spy-only/incubation").json()
    assert mine["days"] == spy_only["days"] > 5
    assert mine["live_return"] == pytest.approx(spy_only["live_return"])
    backtest = seeded.get("/api/strategies/mine/backtest").json()
    assert {weight["symbol"] for weight in backtest["weights"]} == {"SPY", "AAPL"}


def test_turnover_is_one_way_and_costs_are_per_leg(client: TestClient) -> None:
    days = [pendulum.date(2026, 1, 29), pendulum.date(2026, 1, 30), pendulum.date(2026, 2, 2)]
    prices = strategies.Prices(
        dates=days,
        symbols=["A", "B"],
        closes=np.array([[1.0, 1.0], [2.0, 1.0], [2.0, 1.0]]),
        first=0,
    )
    strategy = strategies.InvestmentStrategy.model_validate(
        custom(
            assets=[{"symbol": "A", "weight": 0.5}, {"symbol": "B", "weight": 0.5}],
            rebalance="calendar",
            rebalance_months=list(range(1, 13)),
            cost_rate=0.01,
        )
    )
    backtester = strategies.Backtester(warehouse.get_warehouse(), portfolio_fixtures.TODAY)
    curve = backtester.simulate(strategy, prices, np.array([0.5, 0.5]), 0.0)
    # A doubled: 1.0 of A and 0.5 of B back to 0.75 each sells 0.25 of A and buys 0.25 of B,
    # 1/6 of the portfolio one way; both legs pay the 1% cost.
    assert curve.rebalances == 1
    assert curve.traded == pytest.approx(0.25 / 1.5)
    assert curve.costs == pytest.approx(0.5 * 0.01)
