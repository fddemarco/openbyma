from collections.abc import Iterator

import pytest
import responses
from fastapi import testclient

from tests import byma_fixtures, pipeline_helpers


@pytest.fixture
def built(client: testclient.TestClient) -> Iterator[testclient.TestClient]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        fake = byma_fixtures.FakeByma(mock)
        fake.daily = pipeline_helpers.synthetic_daily(150)
        candles = pipeline_helpers.create_pipeline(
            client,
            "byma_candles",
            "byma",
            {"symbols": ["GGAL"], "include_indices": ["M"], "start_date": "2026-01-01", "delay": 0},
        )
        assert pipeline_helpers.run_pipeline(client, candles)["status"] == "success"
        assert client.post("/api/transform/run").json()["success"]
        pipeline = pipeline_helpers.create_pipeline(
            client, "indicators", "analytics", {"benchmark": "M"}
        )
        run = pipeline_helpers.run_pipeline(client, pipeline)
        assert run["status"] == "success", run
        yield client


def test_signals_explain_when_not_built(client: testclient.TestClient) -> None:
    for path in ("/api/signals", "/api/signals/groups", "/api/signals/GGAL"):
        response = client.get(path)
        assert response.status_code == 404
        assert "indicators" in response.json()["detail"]


def test_latest_counts_match_the_indicator_rows(built: testclient.TestClient) -> None:
    counts = built.get("/api/signals").json()
    bars = built.get("/api/indicators").json()

    assert [row["symbol"] for row in counts] == ["GGAL"]
    bar = next(row for row in bars if row["symbol"] == "GGAL")
    assert counts[0]["positive"] == bar["signals_positive"]
    assert counts[0]["negative"] == bar["signals_negative"]
    assert counts[0]["positive"] + counts[0]["neutral"] + counts[0]["negative"] > 0
    assert sum(entry["positive"] for entry in counts[0]["horizons"]) == counts[0]["positive"]
    statistical = built.get("/api/signals", params={"method": "statistical"}).json()
    assert [row["symbol"] for row in statistical] == ["GGAL"]


def test_breakdown_lists_every_vote_and_counts_only_representatives(
    built: testclient.TestClient,
) -> None:
    groups = built.get("/api/signals/groups").json()
    detail = built.get("/api/signals/GGAL").json()

    assert len(detail["votes"]) == len(groups)
    counted = [vote["vote"] for vote in detail["votes"] if vote["representative"]]
    assert detail["positive"] == counted.count(1)
    assert detail["neutral"] == counted.count(0)
    assert detail["negative"] == counted.count(-1)
    per_group = {vote["group"] for vote in detail["votes"] if vote["representative"]}
    assert len(per_group) == len(counted)
    by_horizon = detail["horizons"]
    assert sum(entry["positive"] for entry in by_horizon) == detail["positive"]
    assert sum(entry["negative"] for entry in by_horizon) == detail["negative"]
    first = detail["votes"][0]
    assert set(first["values"]) == set(first["columns"])

    latest = built.get("/api/signals").json()[0]
    assert (detail["positive"], detail["negative"]) == (latest["positive"], latest["negative"])
    statistical = built.get("/api/signals/GGAL", params={"method": "statistical"}).json()
    assert statistical["votes"][0]["method"] == "statistical"

    assert built.get("/api/signals/NOPE").status_code == 404


def test_pipeline_params_set_the_horizons_and_the_method(built: testclient.TestClient) -> None:
    params: dict[str, object] = {
        "benchmark": "M",
        "horizons": [10, 50, 100, 200],
        "method": "statistical",
    }
    response = built.post(
        "/api/pipelines",
        json={
            "name": "indicators-statistical",
            "source": "indicators",
            "dataset": "analytics",
            "params": params,
        },
    )
    run = pipeline_helpers.run_pipeline(built, response.json()["id"])
    assert run["status"] == "success", run

    groups = built.get("/api/signals/groups", params={"method": "statistical"}).json()
    assert {group["horizon"] for group in groups} <= {10, 50, 100, 200}
    assert 10 in {group["horizon"] for group in groups}
    bar = next(row for row in built.get("/api/indicators").json() if row["symbol"] == "GGAL")
    latest = built.get("/api/signals", params={"method": "statistical"}).json()[0]
    assert bar["signals_positive"] == latest["positive"]
