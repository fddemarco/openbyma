from collections.abc import Iterator

import pytest
import responses
from fastapi.testclient import TestClient

from tests.byma_fixtures import DAILY, FakeByma


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def load_candles(client: TestClient, api_mock: responses.RequestsMock) -> None:
    FakeByma(api_mock)
    params = {
        "symbols": ["GGAL"],
        "include_indices": ["M"],
        "start_date": "2026-09-01",
        "delay": 0,
    }
    pipeline_id = client.post(
        "/api/pipelines",
        json={"name": "byma", "source": "byma_candles", "dataset": "byma", "params": params},
    ).json()["id"]
    run = client.post(f"/api/pipelines/{pipeline_id}/run").json()
    assert client.get(f"/api/runs/{run['id']}").json()["status"] == "success"


def test_transform_builds_byma_models(client: TestClient, api_mock: responses.RequestsMock) -> None:
    load_candles(client, api_mock)

    result = client.post("/api/transform/run").json()
    assert result["success"], result
    tables = {(t["schema_name"], t["table_name"]): t for t in client.get("/api/data/tables").json()}
    bars = len(DAILY["t"])
    assert tables[("marts", "daily_returns")]["row_count"] == bars
    assert tables[("marts", "index_daily_returns")]["row_count"] == bars
    # One ticker has no dollar lines: no rate yet, and the model's unit test passed.
    assert tables[("marts", "dollar_rates")]["row_count"] == 0
    unit_test = (
        "unit_test.openbyma.dollar_rates."
        "dollar_rates_take_the_median_of_pairs_that_traded_on_both_lines"
    )
    assert {"node": unit_test, "status": "pass"} in result["results"]

    preview = client.get("/api/data/tables/marts/daily_returns").json()
    names = [column["name"] for column in preview["columns"]]
    rows = [dict(zip(names, values, strict=True)) for values in preview["rows"]]
    by_date = sorted(rows, key=lambda row: row["trade_date"])
    assert by_date[0]["daily_return"] is None
    second = by_date[1]
    assert second["daily_return"] == pytest.approx(second["close"] / by_date[0]["close"] - 1)


def test_transform_reports_missing_byma_tables(client: TestClient) -> None:
    result = client.post("/api/transform/run").json()
    assert not result["success"]
