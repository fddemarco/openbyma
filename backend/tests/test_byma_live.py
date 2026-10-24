"""Live smoke tests: one call per BYMA endpoint. Run with ``pytest -m live``.

A failure here usually means BYMA changed the undocumented API: check the
path, the ``Options`` header, and the field names in ``transforms.FIELD_MAP``.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.etl.sources.byma import endpoints as ep
from app.etl.sources.byma.client import BymaClient
from app.etl.sources.byma.transforms import has_trading, normalise_quote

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


def _check_fields(rows: list[dict]) -> None:
    assert rows
    for row in rows:
        assert row.keys() >= QUOTE_FIELDS, QUOTE_FIELDS - row.keys()
        if has_trading(normalise_quote(row)):
            assert row.keys() >= TRADED_FIELDS, (row["symbol"], TRADED_FIELDS - row.keys())


@pytest.fixture(scope="module")
def byma():
    return BymaClient(delay=0.5)


def _range(days: int = 14) -> dict[str, int]:
    now = datetime.now(UTC)
    return {"from": int((now - timedelta(days=days)).timestamp()), "to": int(now.timestamp())}


@pytest.mark.parametrize(
    ("endpoint", "symbol"), [(ep.HISTORY, "GGAL 24HS"), (ep.INDEX_HISTORY, "M")]
)
def test_history(byma, endpoint, symbol):
    payload = byma.call(endpoint, params={"symbol": symbol, "resolution": "D", **_range()})
    assert payload["s"] == "ok", payload
    lengths = {len(payload[k]) for k in "tohlcv"}
    assert len(lengths) == 1 and lengths.pop() > 0


def test_quote(byma):
    _check_fields(byma.call(ep.QUOTE, body={"symbol": "GGAL"}))


@pytest.mark.parametrize("panel", sorted(ep.PANELS))
def test_panel(byma, panel):
    rows = byma.call(ep.PANELS[panel])
    assert isinstance(rows, list)
    _check_fields(rows)


def test_search(byma):
    matches = byma.search("GGAL")
    assert any(m["symbol"] == "GGAL" for m in matches)
    assert {"symbol", "description", "type", "market"} <= matches[0].keys()


def test_market_open(byma):
    assert isinstance(byma.call(ep.MARKET_OPEN), bool)
