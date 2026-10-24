import json

import pytest
import responses

from app.etl.sources.byma import endpoints as ep
from app.etl.sources.byma.client import BymaAPIError, BymaClient, unwrap
from tests.byma_fixtures import fixture_name, load

PREFIX = ep.BASE_URL + ep.API_PREFIX


@pytest.fixture
def byma():
    return BymaClient(delay=0, backoff_factor=0)


def _last_request():
    return responses.calls[-1].request


@responses.activate
def test_history_get(byma):
    responses.get(PREFIX + ep.HISTORY.path, json=load(fixture_name(ep.HISTORY.path)))
    params = {"symbol": "GGAL 24HS", "resolution": "D", "from": 1, "to": 2}
    out = byma.call(ep.HISTORY, params=params)

    req = _last_request()
    assert req.method == "GET"
    assert req.url == PREFIX + ep.HISTORY.path + "?symbol=GGAL+24HS&resolution=D&from=1&to=2"
    assert req.headers["Options"] == "renta-variable"
    assert req.headers["Origin"] == ep.BASE_URL
    assert req.headers["Referer"] == ep.BASE_URL + "/"
    assert req.body is None
    assert out["s"] == "ok"


@responses.activate
def test_index_history_get(byma):
    responses.get(PREFIX + ep.INDEX_HISTORY.path, json=load(fixture_name(ep.INDEX_HISTORY.path)))
    byma.call(ep.INDEX_HISTORY, params={"symbol": "M", "resolution": "D", "from": 1, "to": 2})
    assert _last_request().headers["Options"] == "renta-variable"


@responses.activate
def test_quote_post_body_and_unwrap(byma):
    responses.post(PREFIX + ep.QUOTE.path, json=load(fixture_name(ep.QUOTE.path)))
    rows = byma.call(ep.QUOTE, body={"symbol": "GGAL"})

    req = _last_request()
    assert req.method == "POST"
    assert req.headers["Options"] == "technical-details"
    assert json.loads(req.body) == {
        "symbol": "GGAL",
        "settlementType": "2",
        "Content-Type": "application/json",
    }
    assert rows[0]["symbol"] == "GGAL"


@pytest.mark.parametrize("panel", sorted(ep.PANELS))
@responses.activate
def test_panels_post_body_and_unwrap(byma, panel):
    fixture = load(panel)
    responses.post(PREFIX + panel, json=fixture)
    rows = byma.call(ep.PANELS[panel])

    req = _last_request()
    assert req.headers["Options"] == "renta-variable"
    assert json.loads(req.body) == {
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
def test_search(byma):
    responses.post(PREFIX + ep.SEARCH.path, json=load(ep.SEARCH.path))
    matches = byma.search("GGAL")

    req = _last_request()
    assert req.headers["Options"] == "dashboard"
    assert json.loads(req.body) == {"value": "GGAL", "Content-Type": "application/json"}
    assert [m["symbol"] for m in matches] == ["GGAL", "GGALB", "GGALC"]


@responses.activate
def test_market_open(byma):
    responses.get(PREFIX + ep.MARKET_OPEN.path, json=load(ep.MARKET_OPEN.path))
    assert byma.market_open() is True
    assert _last_request().headers["Options"] == "dashboard"


def test_unwrap_shapes():
    assert unwrap({"data": [1]}) == [1]
    assert unwrap([1]) == [1]
    assert unwrap(False) is False
    assert unwrap({"s": "ok"}) == {"s": "ok"}


@responses.activate
def test_400_error_mentions_options_header(byma):
    responses.post(PREFIX + ep.QUOTE.path, status=400, body="x" * 2000)
    with pytest.raises(BymaAPIError) as err:
        byma.call(ep.QUOTE, body={"symbol": "GGAL"})
    msg = str(err.value)
    assert ep.QUOTE.path in msg and "HTTP 400" in msg and "Options header" in msg
    assert "x" * 500 in msg and "x" * 501 not in msg


@responses.activate
def test_retries_5xx_then_succeeds(byma):
    url = PREFIX + ep.MARKET_OPEN.path
    responses.get(url, status=503)
    responses.get(url, json=True)
    assert byma.market_open() is True
    assert len(responses.calls) == 2


def test_tls_verification_stays_on(byma):
    assert byma.session.verify is True
