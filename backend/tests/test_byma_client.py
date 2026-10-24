import json
from typing import Any

import pytest
import responses
from requests import PreparedRequest

from app.etl.sources.byma import BymaAPIError, BymaClient, endpoints
from tests.byma_fixtures import fixture_name, load

PREFIX = endpoints.BASE_URL + endpoints.API_PREFIX


@pytest.fixture
def byma_client() -> BymaClient:
    return BymaClient(delay=0, backoff_factor=0)


def _json_body(request: PreparedRequest) -> Any:
    assert isinstance(request.body, bytes | str), request.body
    return json.loads(request.body)


def _last_request() -> PreparedRequest:
    return responses.calls[-1].request


@responses.activate
def test_history_get(byma_client: BymaClient) -> None:
    responses.get(PREFIX + endpoints.HISTORY.path, json=load(fixture_name(endpoints.HISTORY.path)))
    params = {"symbol": "GGAL 24HS", "resolution": "D", "from": 1, "to": 2}
    payload = byma_client.call(endpoints.HISTORY, params=params)

    request = _last_request()
    assert request.method == "GET"
    assert (
        request.url
        == PREFIX + endpoints.HISTORY.path + "?symbol=GGAL+24HS&resolution=D&from=1&to=2"
    )
    assert request.headers["Options"] == "renta-variable"
    assert request.headers["Origin"] == endpoints.BASE_URL
    assert request.headers["Referer"] == endpoints.BASE_URL + "/"
    assert request.body is None
    assert payload["s"] == "ok"


@responses.activate
def test_index_history_get(byma_client: BymaClient) -> None:
    responses.get(
        PREFIX + endpoints.INDEX_HISTORY.path, json=load(fixture_name(endpoints.INDEX_HISTORY.path))
    )
    byma_client.call(
        endpoints.INDEX_HISTORY, params={"symbol": "M", "resolution": "D", "from": 1, "to": 2}
    )
    assert _last_request().headers["Options"] == "renta-variable"


@responses.activate
def test_quote_post_body_and_unwrap(byma_client: BymaClient) -> None:
    responses.post(PREFIX + endpoints.QUOTE.path, json=load(fixture_name(endpoints.QUOTE.path)))
    rows = byma_client.call(endpoints.QUOTE, body={"symbol": "GGAL"})

    request = _last_request()
    assert request.method == "POST"
    assert request.headers["Options"] == "technical-details"
    assert _json_body(request) == {
        "symbol": "GGAL",
        "settlementType": "2",
        "Content-Type": "application/json",
    }
    assert rows[0]["symbol"] == "GGAL"


@pytest.mark.parametrize("panel", sorted(endpoints.PANELS))
@responses.activate
def test_panels_post_body_and_unwrap(byma_client: BymaClient, panel: str) -> None:
    fixture = load(panel)
    responses.post(PREFIX + panel, json=fixture)
    rows = byma_client.call(endpoints.PANELS[panel])

    request = _last_request()
    assert request.headers["Options"] == "renta-variable"
    assert _json_body(request) == {
        "excludeZeroPxAndQty": False,
        "T2": False,
        "T1": True,
        "T0": False,
        "Content-Type": "application/json",
    }
    # Some panels answer {"data": [...]}, others a bare list.
    assert rows == (fixture["data"] if isinstance(fixture, dict) else fixture)
    assert len(rows) == 3


@responses.activate
def test_search(byma_client: BymaClient) -> None:
    responses.post(PREFIX + endpoints.SEARCH.path, json=load(endpoints.SEARCH.path))
    matches = byma_client.search("GGAL")

    request = _last_request()
    assert request.headers["Options"] == "dashboard"
    assert _json_body(request) == {"value": "GGAL", "Content-Type": "application/json"}
    assert [m.symbol for m in matches] == ["GGAL", "GGALB", "GGALC"]


@responses.activate
def test_market_open(byma_client: BymaClient) -> None:
    responses.get(PREFIX + endpoints.MARKET_OPEN.path, json=load(endpoints.MARKET_OPEN.path))
    assert byma_client.market_open() is True
    assert _last_request().headers["Options"] == "dashboard"


@responses.activate
def test_400_error_mentions_options_header(byma_client: BymaClient) -> None:
    responses.post(PREFIX + endpoints.QUOTE.path, status=400, body="x" * 2000)
    with pytest.raises(BymaAPIError) as raised:
        byma_client.call(endpoints.QUOTE, body={"symbol": "GGAL"})
    message = str(raised.value)
    assert endpoints.QUOTE.path in message and "HTTP 400" in message and "Options header" in message
    assert "x" * 500 in message and "x" * 501 not in message


@responses.activate
def test_retries_5xx_then_succeeds(byma_client: BymaClient) -> None:
    url = PREFIX + endpoints.MARKET_OPEN.path
    responses.get(url, status=503)
    responses.get(url, json=True)
    assert byma_client.market_open() is True
    assert len(responses.calls) == 2


def test_tls_verification_stays_on(byma_client: BymaClient) -> None:
    assert byma_client.session.verify is True
