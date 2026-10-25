import datetime
import os
import pathlib
from collections.abc import Iterator

import pytest
import responses
from fastapi import testclient

from app import portfolio
from app.routers import portfolio as portfolio_router
from tests import byma_fixtures, pipeline_helpers

SYMBOLS = ["ALUA", "BBAR", "BMA", "GGAL"]  # GGAL is not in the panel fixtures
BARS = 180  # all after the pipeline start date, 2026-01-01
LIQUID = {"min_avg_turnover": 0, "min_traded_share": 0.9, "lookback_bars": 60}


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


class RecordingTracker:
    def __init__(self) -> None:
        self.recorded: list[portfolio.PortfolioResult] = []

    def record(
        self, request: portfolio.PortfolioRequest, result: portfolio.PortfolioResult
    ) -> portfolio.ExperimentRef | None:
        self.recorded.append(result)
        return portfolio.ExperimentRef(project="test", group="g1", dashboard_url="http://x")


@pytest.fixture
def tracker(client: testclient.TestClient) -> Iterator[RecordingTracker]:
    recording = RecordingTracker()
    app = client.app
    assert isinstance(app, portfolio_router.fastapi.FastAPI)
    app.dependency_overrides[portfolio_router.get_tracker] = lambda: recording
    yield recording
    app.dependency_overrides.clear()


@pytest.fixture
def loaded(
    client: testclient.TestClient, api_mock: responses.RequestsMock
) -> testclient.TestClient:
    fake = byma_fixtures.FakeByma(api_mock)
    fake.daily = pipeline_helpers.synthetic_daily(BARS)
    fake.daily_by_symbol = {
        symbol: pipeline_helpers.synthetic_daily(BARS, seed=index + 1)
        for index, symbol in enumerate(SYMBOLS)
    }
    candles = pipeline_helpers.create_pipeline(
        client,
        "byma_candles",
        "byma",
        {"symbols": SYMBOLS, "include_indices": ["M"], "start_date": "2026-01-01", "delay": 0},
    )
    assert pipeline_helpers.run_pipeline(client, candles)["status"] == "success"
    assert client.post("/api/transform/run").json()["success"]
    return client


def test_strategies_are_described(client: testclient.TestClient) -> None:
    strategies = client.get("/api/portfolio/strategies").json()
    assert {entry["strategy"] for entry in strategies} == {
        item.value for item in portfolio.Strategy
    }
    assert all(entry["description"] for entry in strategies)


def test_universe_marks_excluded_tickers_with_a_reason(loaded: testclient.TestClient) -> None:
    tickers = loaded.post("/api/portfolio/universe", json=LIQUID).json()
    by_symbol = {ticker["symbol"]: ticker for ticker in tickers}
    assert set(by_symbol) == set(SYMBOLS)
    assert [ticker["included"] for ticker in tickers].count(True) == 3
    assert by_symbol["GGAL"]["reason"] == "panel unknown"
    assert by_symbol["ALUA"]["traded_share"] == pytest.approx(1)
    assert by_symbol["ALUA"]["bars"] == 60

    strict = loaded.post(
        "/api/portfolio/universe", json={**LIQUID, "min_avg_turnover": 1e15}
    ).json()
    assert not any(ticker["included"] for ticker in strict)
    assert {ticker["symbol"]: ticker["reason"] for ticker in strict}["ALUA"] == (
        "turnover below the minimum"
    )

    capped = loaded.post("/api/portfolio/universe", json={**LIQUID, "max_assets": 2}).json()
    assert [ticker["included"] for ticker in capped].count(True) == 2
    assert any(ticker["reason"] == "beyond the 2 most liquid" for ticker in capped)


def test_optimize_backtests_every_strategy(
    loaded: testclient.TestClient, tracker: RecordingTracker
) -> None:
    response = loaded.post(
        "/api/portfolio/optimize",
        json={"universe": LIQUID, "train_bars": 60, "test_bars": 20, "max_weight": 0.6},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    returns = BARS - 1  # the first bar has no return
    assert result["observations"] == returns
    assert len(result["benchmark"]) == returns - 60
    assert result["experiment"]["group"] == "g1"
    assert len(tracker.recorded) == 1
    by_strategy = {entry["strategy"]: entry for entry in result["strategies"]}
    assert set(by_strategy) == {item.value for item in portfolio.Strategy}
    for entry in by_strategy.values():
        assert entry["error"] is None, entry
        assert sum(weight["weight"] for weight in entry["weights"]) == pytest.approx(1, abs=1e-3)
        assert all(weight["weight"] <= 0.6 + 1e-6 for weight in entry["weights"])
        assert {weight["symbol"] for weight in entry["weights"]} <= {"ALUA", "BBAR", "BMA"}
        # Walk-forward folds of 20 bars after the 60-bar training window; a partial last fold
        # is dropped.
        assert len(entry["equity"]) == (returns - 60) // 20 * 20
        dates = [point["trade_date"] for point in entry["equity"]]
        assert dates == sorted(set(dates)), "equity dates must strictly increase (charts need it)"
        assert dates[0] == result["benchmark"][0]["trade_date"]
        partial = entry["partial_equity"]
        assert len(partial) == (returns - 60) % 20
        assert partial[0]["trade_date"] > dates[-1]
        assert partial[-1]["trade_date"] == result["benchmark"][-1]["trade_date"]
        assert entry["metrics"]["total_return"] == pytest.approx(entry["equity"][-1]["value"] - 1)
        assert entry["metrics"]["annualized_volatility"] > 0
    equal = by_strategy["equal_weight"]["weights"]
    assert [weight["weight"] for weight in equal] == pytest.approx([1 / 3] * 3)


def test_optimize_explains_what_is_missing(
    loaded: testclient.TestClient, tracker: RecordingTracker
) -> None:
    few = loaded.post(
        "/api/portfolio/optimize", json={"universe": {**LIQUID, "min_avg_turnover": 1e15}}
    )
    assert few.status_code == 409
    assert "at least 2" in few.json()["detail"]
    short = loaded.post(
        "/api/portfolio/optimize",
        json={"universe": LIQUID, "train_bars": 400, "test_bars": 20},
    )
    assert short.status_code == 409
    assert "train + test" in short.json()["detail"]


def test_universe_needs_the_dbt_models(client: testclient.TestClient) -> None:
    response = client.post("/api/portfolio/universe", json={})
    assert response.status_code == 409


def test_trackio_tracker_records_one_run_per_strategy() -> None:
    directory = pathlib.Path(os.environ["TRACKIO_DIR"])
    tracker = portfolio.TrackioTracker(directory, "http://localhost:7860", project="unit-test")
    day = datetime.date(2026, 10, 1)
    result = portfolio.PortfolioResult(
        start=day,
        end=day,
        observations=1,
        universe=[],
        benchmark=[],
        strategies=[
            portfolio.StrategyResult(
                strategy=portfolio.Strategy.hrp,
                label="HRP",
                weights=[],
                metrics=None,
                equity=[portfolio.EquityPoint(trade_date=day, value=1.01)],
            )
        ],
    )
    reference = tracker.record(portfolio.PortfolioRequest(), result)
    assert reference is not None
    assert reference.project == "unit-test"
    assert (directory / "unit-test.db").exists()


def test_optimize_has_no_partial_window_when_the_windows_fit(
    loaded: testclient.TestClient, tracker: RecordingTracker
) -> None:
    returns = BARS - 1
    test_bars = 17
    assert (returns - 60) % test_bars == 0
    response = loaded.post(
        "/api/portfolio/optimize",
        json={
            "universe": LIQUID,
            "strategies": ["equal_weight"],
            "train_bars": 60,
            "test_bars": test_bars,
        },
    )
    assert response.status_code == 200, response.text
    (entry,) = response.json()["strategies"]
    assert len(entry["equity"]) == returns - 60
    assert entry["partial_equity"] == []
