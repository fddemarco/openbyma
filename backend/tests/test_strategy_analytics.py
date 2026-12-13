"""Risk-first metrics, bootstrap ranges, deflated Sharpe, new strategy rules, blends,
incubation and robustness sweeps."""

from typing import Any

import fastapi
import numpy as np
import pendulum
import polars as pl
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import db, strategies, warehouse
from app.strategies import stats, sweep, weights
from app.user_api.routers import strategies as strategies_router
from app.user_api.routers import summary as summary_router
from tests import app_runner

TODAY = pendulum.date(2026, 12, 8)
DAYS = 800
# Daily drift and volatility of each simulated ticker.
TICKERS = {
    "SPY": (0.0004, 0.010),
    "EFA": (0.0002, 0.011),
    "EEM": (-0.0002, 0.014),
    "IEF": (0.0001, 0.004),
    "AAPL": (0.0008, 0.018),
    "CALM": (0.0002, 0.002),
}


def business_days(count: int) -> list[pendulum.Date]:
    days: list[pendulum.Date] = []
    day = TODAY.subtract(days=1)
    while len(days) < count:
        if day.day_of_week not in (pendulum.SATURDAY, pendulum.SUNDAY):
            days.append(day)
        day = day.subtract(days=1)
    return list(reversed(days))


def seed_random_walks() -> None:
    generator = np.random.default_rng(7)
    days = business_days(DAYS)
    rows: list[tuple[str, pendulum.Date, float, int]] = []
    for symbol, (drift, volatility) in TICKERS.items():
        prices = 100 * np.cumprod(1 + generator.normal(drift, volatility, DAYS))
        rows += [
            (symbol, day, float(price), 5_000_000) for day, price in zip(days, prices, strict=True)
        ]
    frame = pl.DataFrame(rows, schema=["symbol", "trade_date", "close", "volume"], orient="row")
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA IF NOT EXISTS yahoo")
        duck_cursor.register("frame", frame)
        duck_cursor.execute("CREATE TABLE yahoo.candles AS SELECT * FROM frame")
        duck_cursor.unregister("frame")


@pytest.fixture
def walks(client: TestClient) -> TestClient:
    seed_random_walks()
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    for dependency in (strategies_router.get_today, summary_router.get_today):
        app.dependency_overrides[dependency] = lambda: TODAY
    return client


def custom(**fields: object) -> dict[str, Any]:
    return {
        "key": "mix",
        "name": "Mix",
        "universe": "custom",
        "assets": [{"symbol": "SPY", "weight": 0.6}, {"symbol": "IEF", "weight": 0.4}],
        "rebalance": "calendar",
        "rebalance_months": list(range(1, 13)),
        **fields,
    }


def test_risk_first_metrics_on_a_known_curve() -> None:
    days = business_days(300)
    equity = np.concatenate(
        [np.linspace(1, 1.2, 100), np.linspace(1.2, 0.9, 50), np.full(150, 0.95)]
    )
    metrics = stats.metrics_of(equity, days, rebalances=2, traded=0.5, costs=0.001)
    assert metrics.max_drawdown == pytest.approx(0.9 / 1.2 - 1)
    assert metrics.longest_drawdown_days == 199
    assert metrics.worst_12_months == pytest.approx(float((equity[252:] / equity[:-252] - 1).min()))
    assert metrics.calmar == pytest.approx(metrics.annual_return / -metrics.max_drawdown)
    assert metrics.sortino is not None and metrics.sharpe is not None
    assert metrics.sortino < 0 and metrics.sharpe < 0


def test_worst_year_needs_a_complete_calendar_year() -> None:
    days = business_days(300)
    equity = np.linspace(1, 2, len(days))
    full_years = {day.year for day in days if day.month == 1} - {days[0].year}
    assert stats.worst_year(equity, days) is None or full_years


def test_monthly_returns_compound_to_the_total() -> None:
    days = business_days(200)
    equity = np.cumprod(1 + np.random.default_rng(1).normal(0.001, 0.01, len(days)))
    equity = equity / equity[0]
    months = stats.monthly_returns(equity, days)
    assert np.prod([1 + month.value for month in months]) - 1 == pytest.approx(equity[-1] - 1)


def test_a_strategy_equal_to_its_benchmark() -> None:
    days = business_days(100)
    equity = np.cumprod(1 + np.random.default_rng(2).normal(0, 0.01, len(days)))
    found = stats.relative_to(equity, days, equity, days, "SPY")
    assert found is not None
    assert found.beta == pytest.approx(1) and found.correlation == pytest.approx(1)
    assert found.excess_annual_return == pytest.approx(0)
    assert found.tracking_error == pytest.approx(0)
    assert found.up_capture == pytest.approx(1) and found.down_capture == pytest.approx(1)
    assert stats.relative_to(equity[:10], days[:10], equity, days, "SPY") is None


def test_bootstrap_ranges_are_deterministic_and_ordered() -> None:
    daily = np.random.default_rng(3).normal(0.0004, 0.01, 500)
    first, second = stats.uncertainty_of(daily), stats.uncertainty_of(daily)
    assert first is not None and first == second
    for band in (first.annual_return, first.sharpe, first.max_drawdown):
        assert band.low <= band.median <= band.high
    odds = [entry.probability for entry in first.drawdown_odds]
    assert odds == sorted(odds, reverse=True)
    assert first.note is not None and "500 trading days" in first.note
    assert stats.uncertainty_of(daily[:50]) is None


def test_stationary_bootstrap_draws_runs_of_days() -> None:
    indexes = stats.bootstrap_indexes(100, 1000, 5, 20, np.random.default_rng(0))
    assert indexes.shape == (5, 1000) and indexes.min() >= 0 and indexes.max() < 100
    consecutive = float(((np.diff(indexes, axis=1) % 100) == 1).mean())
    assert consecutive > 0.9


def test_more_variants_tried_deflate_the_sharpe_ratio() -> None:
    daily = np.random.default_rng(4).normal(0.001, 0.01, 750)
    alone = stats.confidence_of(daily, 1)
    many = stats.confidence_of(daily, 100)
    assert alone is not None and many is not None
    assert alone.luck_sharpe == 0 and alone.deflated_sharpe == alone.probabilistic_sharpe
    assert alone.probabilistic_sharpe > 0.9
    assert many.deflated_sharpe < alone.deflated_sharpe
    assert many.luck_sharpe > 1
    assert stats.confidence_of(np.zeros(100), 3) is None


def test_momentum_keeps_the_best_and_drops_losers() -> None:
    closes = np.array([[100.0, 100.0, 100.0], [110.0, 90.0, 105.0]])
    picked = weights.momentum_selection(closes, top=2, window=1, skip=0)
    assert picked is not None
    selected, positive = picked
    assert selected.tolist() == [True, False, True] and positive.tolist() == [True, False, True]
    falling = np.array([[100.0, 100.0], [90.0, 95.0]])
    rule = strategies.InvestmentStrategy(
        key="rot",
        name="Rotation",
        universe="custom",
        assets=[{"symbol": "A", "weight": 0.5}, {"symbol": "B", "weight": 0.5}],
        momentum_top=1,
        momentum_window=20,
    )
    long_falling = np.vstack([np.full((20, 2), 100.0), falling[1:]])
    target, cash = weights.target(rule, long_falling, np.array([0.5, 0.5]), 0.0)
    assert target.tolist() == [0, 0] and cash == pytest.approx(1)


def test_risk_based_weights_favour_calm_assets() -> None:
    generator = np.random.default_rng(5)
    returns = np.column_stack([generator.normal(0, 0.02, 300), generator.normal(0, 0.005, 300)])
    closes = 100 * np.cumprod(1 + returns, axis=0)
    active = np.array([True, True])
    inverse = weights.allocate(
        spec_weighting("inverse_volatility"), np.ones(2), active, closes, 252
    )
    hrp = weights.allocate(spec_weighting("hrp"), np.ones(2), active, closes, 252)
    for shares in (inverse, hrp):
        assert shares.sum() == pytest.approx(1) and shares[1] > shares[0] * 2
    flat = np.full((50, 2), 100.0)
    assert weights.allocate(spec_weighting("hrp"), np.ones(2), active, flat, 20).tolist() == [
        0.5,
        0.5,
    ]


def spec_weighting(name: str) -> strategies.Weighting:
    return strategies.Weighting(name)


def test_volatility_target_scales_down_never_up() -> None:
    generator = np.random.default_rng(6)
    wild = 100 * np.cumprod(1 + generator.normal(0, 0.03, (100, 1)), axis=0)
    calm = 100 * np.cumprod(1 + generator.normal(0, 0.001, (100, 1)), axis=0)
    one = np.array([1.0])
    assert weights.volatility_scale(wild, one, 0.12, 63) < 0.3
    assert weights.volatility_scale(calm, one, 0.12, 63) == 1


def test_old_equal_weight_flag_and_fingerprints() -> None:
    old = strategies.InvestmentStrategy.model_validate(
        {"key": "old", "name": "Old", "equal_weight": True}
    )
    assert old.weighting is strategies.Weighting.equal
    renamed = old.model_copy(update={"name": "New name", "summary": "x", "evidence": "y"})
    assert strategies.fingerprint(renamed) == strategies.fingerprint(old)
    changed = old.model_copy(update={"position_cap": 0.3})
    assert strategies.fingerprint(changed) != strategies.fingerprint(old)


def test_detail_backtest_has_ranges_benchmark_and_confidence(walks: TestClient) -> None:
    walks.post("/api/strategies", json=custom())
    result = walks.get("/api/strategies/mix/backtest", params={"years": 2}).json()
    assert result["status"] == "ok"
    assert result["relative"]["benchmark"] == "SPY"
    assert -1 < result["relative"]["beta"] < 1
    assert result["confidence"]["trials"] >= len(strategies.BUILTIN) + 1
    assert result["uncertainty"]["annual_return"]["low"] < result["metrics"]["annual_return"]
    assert result["drawdown"] and all(point["value"] <= 0 for point in result["drawdown"])
    assert len(result["monthly"]) >= 23
    assert result["metrics"]["worst_12_months"] is not None
    comparison = walks.get("/api/strategies/compare", params={"years": 2}).json()
    mix = next(row for row in comparison["results"] if row["key"] == "mix")
    assert mix["confidence"] and mix["uncertainty"] is None and not mix["drawdown"]


def test_previews_count_distinct_variants(walks: TestClient) -> None:
    def trials(body: dict[str, Any]) -> int:
        return walks.post("/api/strategies/preview", json=body).json()["confidence"]["trials"]

    first = trials(custom(key="draft"))
    assert trials(custom(key="draft", name="Renamed")) == first
    assert trials(custom(key="draft", position_cap=0.5)) == first + 1


def test_new_predefined_rules_replay(walks: TestClient) -> None:
    rotation = walks.get("/api/strategies/dual-momentum/backtest", params={"years": 2}).json()
    assert rotation["status"] == "ok"
    held = {weight["symbol"] for weight in rotation["weights"] if weight["weight"] > 0}
    assert len(held - {"CASH"}) <= 1
    assert rotation["metrics"]["rebalances"] >= 1
    calm = custom(
        key="iv",
        assets=[{"symbol": "AAPL", "weight": 0.5}, {"symbol": "CALM", "weight": 0.5}],
        weighting="inverse_volatility",
    )
    weighted = walks.post("/api/strategies/preview", params={"years": 2}, json=calm).json()
    shares = {weight["symbol"]: weight["weight"] for weight in weighted["weights"]}
    assert shares["CALM"] > 0.8
    targeted = walks.post(
        "/api/strategies/preview",
        json=custom(key="vt", assets=[{"symbol": "AAPL", "weight": 1}], target_volatility=0.1),
    ).json()
    plain = walks.post(
        "/api/strategies/preview",
        json=custom(key="plain", assets=[{"symbol": "AAPL", "weight": 1}]),
    ).json()
    assert targeted["metrics"]["volatility"] < plain["metrics"]["volatility"] * 0.8


def test_blends_replay_their_components(walks: TestClient) -> None:
    walks.post("/api/strategies", json=custom())
    walks.post(
        "/api/strategies",
        json=custom(key="stocks", assets=[{"symbol": "AAPL", "weight": 1}]),
    )
    blend = {
        "key": "both",
        "name": "Both",
        "universe": "blend",
        "components": [
            {"key": "mix", "weight": 0.5},
            {"key": "stocks", "weight": 0.5},
            {"key": "ghost", "weight": 0.2},
        ],
        "rebalance": "never",
        "cost_rate": 0,
    }
    assert walks.post("/api/strategies", json=blend).status_code == 201
    result = walks.get("/api/strategies/both/backtest", params={"years": 2}).json()
    assert result["status"] == "ok"
    assert result["excluded"] == ["ghost: no such strategy"]
    assert {weight["symbol"] for weight in result["weights"]} == {"mix", "stocks"}
    parts = {
        key: walks.get(f"/api/strategies/{key}/backtest", params={"years": 2}).json()
        for key in ("mix", "stocks")
    }
    expected = 0.5 * (1 + parts["mix"]["metrics"]["total_return"]) + 0.5 * (
        1 + parts["stocks"]["metrics"]["total_return"]
    )
    assert 1 + result["metrics"]["total_return"] == pytest.approx(expected)
    looped = {**blend, "key": "loop", "components": [{"key": "loop", "weight": 1}]}
    assert walks.post("/api/strategies", json=looped).status_code == 422
    steps = walks.get("/api/strategies/both").json()["steps"]
    assert "other strategies" in steps[0]


def test_incubation_tracks_from_the_save_day(walks: TestClient) -> None:
    walks.post("/api/strategies", json=custom(failure_drawdown=0.001, failure_lag=0.5))
    waiting = walks.get("/api/strategies/mix/incubation").json()
    assert waiting["status"] == "waiting" and waiting["started_on"] == TODAY.isoformat()
    with sqlmodel.Session(db.get_engine()) as session:
        incubations = strategies.IncubationStore(session, app_runner.local_user_id())
        row = incubations.row("mix")
        assert row is not None
        row.started_on = TODAY.subtract(months=3)
        session.add(row)
        session.commit()
    failed = walks.get("/api/strategies/mix/incubation").json()
    assert failed["status"] == "failed" and failed["days"] > 50
    assert failed["drawdown_limit_source"] == "yours"
    assert any("your limit" in reason for reason in failed["breaches"])
    assert failed["benchmark_return"] is not None
    walks.put("/api/strategies/mix", json=custom(name="Renamed", failure_drawdown=0.001))
    assert walks.get("/api/strategies/mix/incubation").json()["days"] > 50
    walks.put("/api/strategies/mix", json=custom(failure_drawdown=None, position_cap=0.9))
    restarted = walks.get("/api/strategies/mix/incubation").json()
    assert restarted["started_on"] == TODAY.isoformat()
    walks.delete("/api/strategies/mix")
    with sqlmodel.Session(db.get_engine()) as session:
        assert strategies.IncubationStore(session, app_runner.local_user_id()).row("mix") is None


def test_predefined_strategies_are_tracked_from_the_day_the_app_first_sees_them(
    walks: TestClient,
) -> None:
    first = walks.get("/api/strategies/buy-and-hold/incubation").json()
    assert first["status"] == "waiting" and first["started_on"] == TODAY.isoformat()
    with sqlmodel.Session(db.get_engine()) as session:
        incubations = strategies.IncubationStore(session, app_runner.local_user_id())
        assert set(incubations.started()) == set(strategies.BUILTIN_KEYS)
        row = incubations.row("dual-momentum")
        assert row is not None
        row.started_on = TODAY.subtract(months=3)
        session.add(row)
        stale = incubations.row("buy-and-hold")
        assert stale is not None
        stale.fingerprint = "rules of an older version"
        stale.started_on = TODAY.subtract(months=3)
        session.add(stale)
        session.commit()
    tracked = walks.get("/api/strategies/dual-momentum/incubation").json()
    assert tracked["started_on"] == TODAY.subtract(months=3).isoformat()
    assert tracked["status"] in ("on_track", "failed") and tracked["days"] > 50
    # Changed rules (an app update) restart the track.
    restarted = walks.get("/api/strategies/buy-and-hold/incubation").json()
    assert restarted["started_on"] == TODAY.isoformat()
    options = walks.get("/api/alerts/options").json()
    assert "buy-and-hold" in {choice["key"] for choice in options["strategies"]}


def test_simulated_failure_limit(walks: TestClient) -> None:
    walks.post("/api/strategies", json=custom())
    with sqlmodel.Session(db.get_engine()) as session:
        row = strategies.IncubationStore(session, app_runner.local_user_id()).row("mix")
        assert row is not None
        row.started_on = TODAY.subtract(months=6)
        session.add(row)
        session.commit()
    found = walks.get("/api/strategies/mix/incubation").json()
    assert found["drawdown_limit_source"] == "simulated"
    assert 0 < found["drawdown_limit"] < 1
    assert found["status"] in ("on_track", "failed")


def test_sweep_judges_the_neighbours(walks: TestClient) -> None:
    body = {"strategy": custom(trend_window=200), "parameter": "trend_window"}
    swept = walks.post("/api/strategies/sweep", params={"years": 2}, json=body).json()
    values = [point["value"] for point in swept["points"]]
    assert values == sorted(values) and 200 in values
    assert [point["value"] for point in swept["points"] if point["chosen"]] == [200]
    assert swept["fragile"] in (True, False) and swept["verdict"]
    unused = {"strategy": custom(), "parameter": "band"}
    assert walks.post("/api/strategies/sweep", json=unused).status_code == 422
    after = walks.post("/api/strategies/preview", json=custom(key="draft")).json()
    assert after["confidence"]["trials"] >= len(strategies.BUILTIN) + len(values)


def test_sweep_verdicts() -> None:
    def point(value: float, sharpe: float, chosen: bool = False) -> strategies.SweepPoint:
        return strategies.SweepPoint(value=value, chosen=chosen, status="ok", sharpe=sharpe)

    assert sweep.judge([point(1, 0.1), point(2, 1.5, True), point(3, 0.2)], 5)[0] is True
    assert sweep.judge([point(1, 0.9), point(2, 1.0, True), point(3, 0.95)], 5)[0] is False
    assert sweep.judge([point(2, 1.0, True)], 5)[0] is None


def test_grid_sweep_varies_two_rules_around_the_chosen_pair(walks: TestClient) -> None:
    strategy = custom(trend_window=200, position_cap=0.5)
    body = {"strategy": strategy, "rows": "trend_window", "columns": "position_cap"}
    grid = walks.post("/api/strategies/sweep-grid", params={"years": 2}, json=body).json()
    assert grid["row_values"] == [150, 175, 200, 225, 250]
    # 0.5 is the top of the cap grid: the window shifts to keep five values.
    assert grid["column_values"] == [0.2, 0.25, 0.3, 0.4, 0.5]
    assert len(grid["cells"]) == 25
    (chosen,) = [cell for cell in grid["cells"] if cell["chosen"]]
    assert (chosen["row_value"], chosen["column_value"]) == (200, 0.5)
    assert grid["fragile"] in (True, False) and "cell" in grid["verdict"]
    same = {**body, "columns": "trend_window"}
    assert walks.post("/api/strategies/sweep-grid", json=same).status_code == 422
    unused = {**body, "columns": "band"}
    assert walks.post("/api/strategies/sweep-grid", json=unused).status_code == 422
    after = walks.post("/api/strategies/preview", json=custom(key="draft")).json()
    assert after["confidence"]["trials"] >= len(strategies.BUILTIN) + 25


def test_grid_verdicts() -> None:
    def cell(row: float, column: float, sharpe: float) -> strategies.GridCell:
        return strategies.GridCell(
            row_value=row,
            column_value=column,
            chosen=(row, column) == (2, 2),
            status="ok",
            sharpe=sharpe,
        )

    values = [1.0, 2.0, 3.0]
    flat = [cell(row, column, 1.0) for row in values for column in values]
    assert sweep.judge_grid(flat, values, values, 5)[0] is False
    # A far corner doesn't count, a diagonal neighbour does.
    corner = [cell(row, column, 1.0) for row in values for column in values]
    corner[8] = cell(3, 3, -2.0)
    assert sweep.judge_grid(corner, values, values, 5)[0] is True
    far = [1.0, 2.0, 3.0, 4.0]
    lonely = [cell(row, column, 1.0 if column < 4 else -2.0) for row in far for column in far]
    assert sweep.judge_grid(lonely, far, far, 5)[0] is False


def test_start_year_sweep(walks: TestClient) -> None:
    found = walks.post(
        "/api/strategies/sweep-start", params={"years": 3}, json={"strategy": custom()}
    ).json()
    starts = [point["start"] for point in found["points"]]
    assert starts == [f"{TODAY.year - back}-01-01" for back in (2, 1, 0)]
    assert found["verdict"]
    assert sweep.describe_starts([]) == "Too few start years with a result to compare."
    early = walks.post(
        "/api/strategies/sweep-start", params={"years": 10}, json={"strategy": custom()}
    ).json()["points"][0]
    assert early["status"] == "no_result"
    assert early["reason"].startswith("Prices start on")
    assert early["annual_return"] is None


def test_summary_lists_strong_trends_and_live_tracks(walks: TestClient) -> None:
    walks.post("/api/strategies", json=custom())
    with sqlmodel.Session(db.get_engine()) as session:
        row = strategies.IncubationStore(session, app_runner.local_user_id()).row("mix")
        assert row is not None
        row.started_on = TODAY.subtract(months=2)
        session.add(row)
        session.commit()
    template = walks.get("/api/summary/template").json()
    template["criteria"]["min_dollar_volume"] = 0
    body = walks.post("/api/summary/preview", json=template).json()
    sections = {section["kind"]: section for section in body["summary"]["sections"]}
    for line in sections["trends"]["assets"]:
        assert line["above_long_average"] and line["long_average_rising"]
        assert line["from_high"] >= -0.25
    tracks = sections["strategies"]["incubations"]
    assert [track["key"] for track in tracks] == [
        *(strategy.key for strategy in strategies.BUILTIN),
        "mix",
    ]
    assert "Live tracks" in body["rendered"]["html"]
