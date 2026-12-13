"""Synthetic BYMA history and helpers to run pipelines through the API in tests."""

import numpy as np
import pendulum
import responses
from fastapi import testclient

from tests import byma_fixtures

TICKER_BARS = 150
PANEL_SYMBOLS = ["ALUA", "BBAR", "BMA", "GGAL"]  # GGAL is not in the panel fixtures
PANEL_BARS = 180  # all after the pipeline start date, 2026-01-01


def synthetic_daily(count: int, seed: int = 0) -> dict[str, list[float]]:
    """``count`` weekday bars ending 2026-09-22, stamped 03:00 UTC like BYMA's."""
    days: list[pendulum.DateTime] = []
    day = pendulum.datetime(2026, 9, 22, 3)
    while len(days) < count:
        if day.day_of_week not in (pendulum.SATURDAY, pendulum.SUNDAY):
            days.append(day)
        day = day.subtract(days=1)
    days.reverse()
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(rng.normal(0.001, 0.02, count)))
    opens = np.r_[close[0], close[:-1]]
    return {
        "t": [float(day.int_timestamp) for day in days],
        "o": opens.tolist(),
        "h": (np.maximum(opens, close) * 1.01).tolist(),
        "l": (np.minimum(opens, close) * 0.99).tolist(),
        "c": close.tolist(),
        "v": rng.integers(1_000, 50_000, count).astype(float).tolist(),
    }


def create_pipeline(
    client: testclient.TestClient, source: str, dataset: str, params: dict[str, object]
) -> int:
    response = client.post(
        "/api/pipelines",
        json={"name": source, "source": source, "dataset": dataset, "params": params},
    )
    return response.json()["id"]


def run_pipeline(client: testclient.TestClient, pipeline_id: int) -> dict[str, object]:
    run = client.post(f"/api/pipelines/{pipeline_id}/run").json()
    return client.get(f"/api/runs/{run['id']}").json()


def load_and_transform(
    client: testclient.TestClient,
    daily: dict[str, list[float]],
    symbols: list[str],
    by_symbol: dict[str, dict[str, list[float]]] | None = None,
) -> None:
    """Load ``symbols`` and the Merval from a fake BYMA serving ``daily``, then run dbt."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        fake = byma_fixtures.FakeByma(mock)
        fake.daily = daily
        fake.daily_by_symbol = by_symbol or {}
        candles = create_pipeline(
            client,
            "byma_candles",
            "byma",
            {"symbols": symbols, "include_indices": ["M"], "start_date": "2026-01-01", "delay": 0},
        )
        assert run_pipeline(client, candles)["status"] == "success"
    assert client.post("/api/transform/run").json()["success"]


def build_ticker(client: testclient.TestClient) -> None:
    """GGAL and the Merval (the same synthetic series) loaded, and dbt run."""
    load_and_transform(client, synthetic_daily(TICKER_BARS), ["GGAL"])


def build_ticker_indicators(client: testclient.TestClient) -> None:
    """``build_ticker`` plus the indicators pipeline, benchmarked on the Merval."""
    build_ticker(client)
    indicators = create_pipeline(client, "indicators", "analytics", {"benchmark": "M"})
    run = run_pipeline(client, indicators)
    assert run["status"] == "success", run


def build_panel(client: testclient.TestClient) -> None:
    """Four tickers with different synthetic histories and the Merval loaded, and dbt run."""
    load_and_transform(
        client,
        synthetic_daily(PANEL_BARS),
        PANEL_SYMBOLS,
        {
            symbol: synthetic_daily(PANEL_BARS, seed=index + 1)
            for index, symbol in enumerate(PANEL_SYMBOLS)
        },
    )


def build_panel_indicators(client: testclient.TestClient) -> None:
    """``build_panel`` plus the indicators pipeline, benchmarked on the Merval."""
    build_panel(client)
    indicators = create_pipeline(client, "indicators", "analytics", {"benchmark": "M"})
    run = run_pipeline(client, indicators)
    assert run["status"] == "success", run
