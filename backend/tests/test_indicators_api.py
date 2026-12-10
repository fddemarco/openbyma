import pathlib
from collections.abc import Iterator

import pytest
from fastapi import testclient

from tests import app_runner, pipeline_helpers


@pytest.fixture
def transformed(
    snapshots: app_runner.Snapshots, tmp_path: pathlib.Path
) -> Iterator[testclient.TestClient]:
    """Candles loaded and dbt run, the indicators pipeline not yet."""
    with snapshots.client("ticker", pipeline_helpers.build_ticker, tmp_path) as client:
        yield client


@pytest.fixture
def built(
    snapshots: app_runner.Snapshots, tmp_path: pathlib.Path
) -> Iterator[testclient.TestClient]:
    with snapshots.client(
        "ticker-indicators", pipeline_helpers.build_ticker_indicators, tmp_path
    ) as client:
        yield client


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
    assert len(bars) == pipeline_helpers.TICKER_BARS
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
    assert len(bars) == pipeline_helpers.TICKER_BARS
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
    assert results[0]["name"] == "BANCO MACRO S.A."

    [ggal] = built.get("/api/search", params={"q": "gga"}).json()
    assert ggal["symbol"] == "GGAL"
    assert ggal["has_indicators"] is True

    assert built.get("/api/search", params={"q": "%"}).json() != []
    assert built.get("/api/search", params={"q": "zzz"}).json() == []
    assert built.get("/api/search", params={"q": ""}).status_code == 422


def test_search_without_data(client: testclient.TestClient) -> None:
    assert client.get("/api/search", params={"q": "GG"}).json() == []


def test_search_matches_company_names(built: testclient.TestClient) -> None:
    [macro] = built.get("/api/search", params={"q": "macro"}).json()
    assert macro["symbol"] == "BMA"
    assert macro["name"] == "BANCO MACRO S.A."
    assert macro["matched"] == "name"
    assert macro["local_symbol"] is None

    banks = built.get("/api/search", params={"q": "b"}).json()
    assert [(bank["symbol"], bank["matched"]) for bank in banks] == [
        ("BMA", "symbol"),
        ("BBAR", "symbol"),
    ]
    assert [bank["symbol"] for bank in built.get("/api/search", params={"q": "ban"}).json()] == [
        "BMA"
    ]
