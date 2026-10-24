"""Live smoke tests: one call per BYMA endpoint. Run with ``pytest -m live``.

A failure here usually means BYMA changed the undocumented API: check the
path, the ``Options`` header, and the field names in ``transforms.FIELD_MAP``.
"""

from typing import Any

import pendulum
import pytest

from app.etl.sources.byma import BymaClient, MarketRow, endpoints

pytestmark = pytest.mark.live

QUOTE_FIELDS = {
    "symbol",
    "settlementType",
    "openingPrice",
    "tradingHighPrice",
    "tradingLowPrice",
    "settlementPrice",
    "closingPrice",
    "previousClosingPrice",
    "imbalance",
    "volume",
    "volumeAmount",
    "numberOfOrders",
    "bidPrice",
    "quantityBid",
    "offerPrice",
    "quantityOffer",
    "denominationCcy",
    "securityType",
    "market",
}


# Only present on rows that traded: on non-trading days BYMA zeroes the rows
# and omits these keys (observed 2026-10-24).
TRADED_FIELDS = {"tradeHour"}


def _check_fields(rows: list[dict[str, Any]]) -> None:
    assert rows
    for row in rows:
        assert row.keys() >= QUOTE_FIELDS, QUOTE_FIELDS - row.keys()
        if MarketRow.model_validate(row).has_trading():
            assert row.keys() >= TRADED_FIELDS, (row["symbol"], TRADED_FIELDS - row.keys())


@pytest.fixture(scope="module")
def byma_client() -> BymaClient:
    return BymaClient(delay=0.5)


def _range(days: int = 14) -> dict[str, int]:
    now = pendulum.now("UTC")
    return {"from": int(now.subtract(days=days).timestamp()), "to": int(now.timestamp())}


@pytest.mark.parametrize(
    ("endpoint", "symbol"), [(endpoints.HISTORY, "GGAL 24HS"), (endpoints.INDEX_HISTORY, "M")]
)
def test_history(byma_client: BymaClient, endpoint: endpoints.Endpoint, symbol: str) -> None:
    payload = byma_client.call(endpoint, params={"symbol": symbol, "resolution": "D", **_range()})
    assert payload["s"] == "ok", payload
    lengths = {len(payload[k]) for k in "tohlcv"}
    assert len(lengths) == 1 and lengths.pop() > 0


def test_quote(byma_client: BymaClient) -> None:
    _check_fields(byma_client.call(endpoints.QUOTE, body={"symbol": "GGAL"}))


@pytest.mark.parametrize("panel", sorted(endpoints.PANELS))
def test_panel(byma_client: BymaClient, panel: str) -> None:
    rows = byma_client.call(endpoints.PANELS[panel])
    assert isinstance(rows, list)
    _check_fields(rows)


def test_search(byma_client: BymaClient) -> None:
    matches = byma_client.search("GGAL")
    assert any(m.symbol == "GGAL" for m in matches)
    assert all(m.description and m.instrument_type and m.market for m in matches)


def test_market_open(byma_client: BymaClient) -> None:
    assert isinstance(byma_client.call(endpoints.MARKET_OPEN), bool)
