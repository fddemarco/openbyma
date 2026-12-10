from collections.abc import Iterator

import pytest
import responses
from fastapi import testclient

from tests import byma_fixtures, pipeline_helpers

BARS = 150


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture
def transformed(
    client: testclient.TestClient, api_mock: responses.RequestsMock
) -> testclient.TestClient:
    """Candles loaded and dbt run, the indicators pipeline not yet."""
    fake = byma_fixtures.FakeByma(api_mock)
    fake.daily = pipeline_helpers.synthetic_daily(BARS)
    candles = pipeline_helpers.create_pipeline(
        client,
        "byma_candles",
        "byma",
        {"symbols": ["GGAL"], "include_indices": ["M"], "start_date": "2026-01-01", "delay": 0},
    )
    assert pipeline_helpers.run_pipeline(client, candles)["status"] == "success"
    assert client.post("/api/transform/run").json()["success"]
    return client


@pytest.fixture
def built(transformed: testclient.TestClient) -> testclient.TestClient:
    client = transformed
    indicators = pipeline_helpers.create_pipeline(
        client, "indicators", "analytics", {"benchmark": "M"}
    )
    run = pipeline_helpers.run_pipeline(client, indicators)
    assert run["status"] == "success", run
    return client


def test_catalog_lists_every_indicator(client: testclient.TestClient) -> None:
    catalog = client.get("/api/indicators/catalog").json()
    columns = {entry["column"] for entry in catalog}
    assert {"rsi_14", "macd", "garch_vol", "cvar_95_60", "cdl_bullish"} <= columns
    rsi = next(entry for entry in catalog if entry["column"] == "rsi_14")
    assert rsi["pane"] == "separate"
    assert rsi["reference_lines"] == [30, 50, 70]


def test_endpoints_explain_when_indicators_are_not_built(client: testclient.TestClient) -> None:
    for path in ("/api/indicators", "/api/indicators/GGAL"):
        response = client.get(path)
        assert response.status_code == 404
        assert "indicators" in response.json()["detail"]


def test_indicators_pipeline_fails_without_the_dbt_models(client: testclient.TestClient) -> None:
    pipeline = pipeline_helpers.create_pipeline(client, "indicators", "analytics", {})
    run = pipeline_helpers.run_pipeline(client, pipeline)
    assert run["status"] == "failed"
    assert "run dbt first" in str(run["error"])


def test_latest_bar_per_ticker(built: testclient.TestClient) -> None:
    rows = built.get("/api/indicators").json()
    assert [(row["symbol"], row["settlement"]) for row in rows] == [("GGAL", "24HS")]
    latest = rows[0]
    assert latest["trade_date"] == "2026-09-22"
    assert 0 <= latest["rsi_14"] <= 100
    # The fake serves the same series for the ticker and the index.
    assert latest["beta_60"] == pytest.approx(1)
    assert latest["garch_vol"] is not None
    assert built.get("/api/indicators", params={"panel": "cedears"}).json() == []


def test_ticker_history(built: testclient.TestClient) -> None:
    ticker = built.get("/api/indicators/GGAL").json()
    assert ticker["settlement"] == "24HS"
    assert ticker["has_indicators"]
    bars = ticker["bars"]
    assert len(bars) == BARS
    assert [bar["trade_date"] for bar in bars] == sorted(bar["trade_date"] for bar in bars)
    assert bars[0]["sma_20"] is None
    assert bars[-1]["sma_20"] is not None

    window = built.get(
        "/api/indicators/GGAL", params={"start": "2026-09-01", "end": "2026-09-10"}
    ).json()["bars"]
    assert [bar["trade_date"] for bar in window][0] == "2026-09-01"
    assert window[-1]["trade_date"] == "2026-09-10"

    assert built.get("/api/indicators/NOPE").status_code == 404


def test_ticker_without_indicators_shows_its_candles(transformed: testclient.TestClient) -> None:
    ticker = transformed.get("/api/indicators/GGAL").json()
    assert not ticker["has_indicators"]
    bars = ticker["bars"]
    assert len(bars) == BARS
    assert bars[-1]["close"] > 0
    assert bars[-1]["daily_return"] is not None
    assert bars[-1]["sma_20"] is None

    window = transformed.get(
        "/api/indicators/GGAL", params={"start": "2026-09-01", "end": "2026-09-10"}
    ).json()["bars"]
    assert window[0]["trade_date"] == "2026-09-01"
    assert window[-1]["trade_date"] == "2026-09-10"

    assert transformed.get("/api/indicators/NOPE").status_code == 404


def test_targets_for_the_latest_and_a_past_bar(built: testclient.TestClient) -> None:
    latest = built.get("/api/indicators/GGAL/targets").json()
    assert latest["as_of"] == "2026-09-22"
    assert latest["method"] == "volatility"
    assert [target["horizon"] for target in latest["targets"]] == [2, 4, 8, 16]
    assert all(target["buy"] < latest["close"] < target["sell"] for target in latest["targets"])
    assert all(target["realized_close"] is None for target in latest["targets"])

    past = built.get(
        "/api/indicators/GGAL/targets",
        params={"as_of": "2026-09-01", "method": "atr", "confidence": 0.9, "horizons": [2, 8]},
    ).json()
    assert past["as_of"] == "2026-09-01"
    assert [target["horizon"] for target in past["targets"]] == [2, 8]
    assert all(target["within"] is not None for target in past["targets"])

    assert built.get("/api/indicators/GGAL/targets", params={"horizons": [0]}).status_code == 422
    assert built.get("/api/indicators/GGAL/targets", params={"confidence": 1}).status_code == 422


def test_search_matches_ticker_prefixes(built: testclient.TestClient) -> None:
    results = built.get("/api/search", params={"q": "b"}).json()
    assert [result["symbol"] for result in results] == ["BMA", "BBAR"]
    assert results[0]["panel"] == "leading-equity"
    assert results[0]["has_indicators"] is False
    assert results[0]["name"] is None

    [ggal] = built.get("/api/search", params={"q": "gga"}).json()
    assert ggal["symbol"] == "GGAL"
    assert ggal["has_indicators"] is True

    assert built.get("/api/search", params={"q": "%"}).json() != []
    assert built.get("/api/search", params={"q": "zzz"}).json() == []
    assert built.get("/api/search", params={"q": ""}).status_code == 422


def test_search_without_data(client: testclient.TestClient) -> None:
    assert client.get("/api/search", params={"q": "GG"}).json() == []
