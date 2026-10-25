"""Synthetic BYMA history and helpers to run pipelines through the API in tests."""

import numpy as np
import pendulum
from fastapi import testclient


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
