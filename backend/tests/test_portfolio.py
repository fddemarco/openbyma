import datetime
import os
import pathlib
from collections.abc import Iterator

import pytest
from fastapi import testclient

from app import portfolio
from app.user_api.routers import portfolio as portfolio_router
from tests import app_runner, pipeline_helpers

SYMBOLS = pipeline_helpers.PANEL_SYMBOLS
BARS = pipeline_helpers.PANEL_BARS
LIQUID = {"min_avg_turnover": 0, "min_traded_share": 0.9, "lookback_bars": 60}


class RecordingTracker:
    def __init__(self) -> None:
        self.recorded: list[portfolio.PortfolioResult] = []

    def record(
        self, request: portfolio.PortfolioRequest, result: portfolio.PortfolioResult
    ) -> portfolio.ExperimentRef | None:
        self.recorded.append(result)
        return portfolio.ExperimentRef(project="test", group="g1", dashboard_url="http://x")


@pytest.fixture
def tracker(loaded: testclient.TestClient) -> Iterator[RecordingTracker]:
    recording = RecordingTracker()
    app = loaded.app
    assert isinstance(app, portfolio_router.fastapi.FastAPI)
    app.dependency_overrides[portfolio_router.get_tracker] = lambda: recording
    yield recording
    app.dependency_overrides.clear()


@pytest.fixture
def loaded(
    snapshots: app_runner.Snapshots, tmp_path: pathlib.Path
) -> Iterator[testclient.TestClient]:
    with snapshots.client("panel", pipeline_helpers.build_panel, tmp_path) as client:
        yield client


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
    # Without a risk cap, the strategy that needs one is skipped.
    assert set(by_strategy) == {item.value for item in portfolio.Strategy} - {"max_return_capped"}
    for entry in by_strategy.values():
        assert entry["error"] is None, entry
        assert entry["risk"] is None
        assert entry["metrics"]["cdar_95"] >= 0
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


def test_risk_measures_list_presets_and_references(client: testclient.TestClient) -> None:
    measures = client.get("/api/portfolio/risk-measures").json()
    assert [entry["measure"] for entry in measures] == ["volatility", "cvar", "cdar"]
    for entry in measures:
        assert [preset["profile"] for preset in entry["presets"]] == [
            "conservative",
            "moderate",
            "aggressive",
        ]
        limits = [preset["limit"] for preset in entry["presets"]]
        assert limits == sorted(limits)
        assert entry["references"]
        assert all(reference["url"].startswith("https://") for reference in entry["references"])
        assert entry["method"] and entry["definition"] and entry["interpretation"]


def test_strategies_say_which_take_the_cap(client: testclient.TestClient) -> None:
    strategies = {
        entry["strategy"]: entry for entry in client.get("/api/portfolio/strategies").json()
    }
    assert strategies["min_variance"]["enforces_cap"]
    assert not strategies["hrp"]["enforces_cap"]
    assert strategies["max_return_capped"]["needs_cap"]
    assert not strategies["max_sharpe"]["needs_cap"]


@pytest.mark.parametrize("measure", ["volatility", "cvar", "cdar"])
def test_a_loose_cap_holds_on_every_window(
    loaded: testclient.TestClient, tracker: RecordingTracker, measure: str
) -> None:
    response = loaded.post(
        "/api/portfolio/optimize",
        json={
            "universe": LIQUID,
            "train_bars": 60,
            "test_bars": 20,
            "max_weight": 0.6,
            "risk_cap": {"measure": measure, "limit": 5},
        },
    )
    assert response.status_code == 200, response.text
    by_strategy = {entry["strategy"]: entry for entry in response.json()["strategies"]}
    assert set(by_strategy) == {item.value for item in portfolio.Strategy}
    for name, entry in by_strategy.items():
        assert entry["error"] is None, entry
        check = entry["risk"]
        assert check["measure"] == measure
        assert check["limit"] == 5
        assert check["enforced"] == (
            name in {"min_variance", "max_sharpe", "min_cvar", "max_return_capped"}
        )
        assert check["windows"] == (BARS - 1 - 60) // 20
        assert check["windows_over_cap"] == 0
        assert check["realized"] > 0
        assert not check["breached"]
        assert sum(weight["weight"] for weight in entry["weights"]) == pytest.approx(1, abs=1e-3)


def test_an_unreachable_cap_falls_back_to_the_least_risky_mix(
    loaded: testclient.TestClient, tracker: RecordingTracker
) -> None:
    response = loaded.post(
        "/api/portfolio/optimize",
        json={
            "universe": LIQUID,
            "strategies": ["min_variance", "max_sharpe", "max_return_capped", "equal_weight"],
            "train_bars": 60,
            "test_bars": 20,
            "max_weight": 0.6,
            "risk_cap": {"measure": "volatility", "limit": 0.0001},
        },
    )
    assert response.status_code == 200, response.text
    by_strategy = {entry["strategy"]: entry for entry in response.json()["strategies"]}
    for entry in by_strategy.values():
        assert entry["error"] is None, entry
        check = entry["risk"]
        assert check["windows_over_cap"] == check["windows"]
        assert check["breached"]
    # Every enforced strategy lands on the same least risky mix.
    weights = {
        name: [round(weight["weight"], 3) for weight in by_strategy[name]["weights"]]
        for name in ("min_variance", "max_sharpe", "max_return_capped")
    }
    assert weights["max_sharpe"] == weights["max_return_capped"]


def test_risk_cap_validates_its_limit(
    loaded: testclient.TestClient, tracker: RecordingTracker
) -> None:
    for limit in (0, -0.1, 6):
        response = loaded.post(
            "/api/portfolio/optimize",
            json={"universe": LIQUID, "risk_cap": {"measure": "volatility", "limit": limit}},
        )
        assert response.status_code == 422
