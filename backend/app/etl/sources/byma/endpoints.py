"""Declarative registry of the BYMA Open Data endpoints this project uses.

Ported from carvalab/openbymadata (MIT), ``internal/api/endpoints.go``. Each
entry carries its path, HTTP method, the ``Options`` header the website sends
for it (requests without the right value can be rejected with HTTP 400), and
the default JSON body. To support another endpoint, add one constant here.
"""

import dataclasses
from typing import Any, Literal

BASE_URL = "https://open.bymadata.com.ar"
API_PREFIX = "/vanoms-be-core/rest/api/bymadata/free/"

# The website puts this key inside the JSON body; the API expects it, so keep it.
_JSON_MARKER = {"Content-Type": "application/json"}


@dataclasses.dataclass(frozen=True)
class Endpoint:
    path: str
    method: Literal["GET", "POST"]
    options_header: str | None
    default_body: dict[str, Any] | None = dataclasses.field(default=None, hash=False)


HISTORY = Endpoint("chart/historical-series/history", "GET", "renta-variable")
INDEX_HISTORY = Endpoint("chart/index-historical-series/history", "GET", "renta-variable")

QUOTE = Endpoint(
    "bnown/fichatecnica/especies/cotizacion",
    "POST",
    "technical-details",
    {"symbol": "", "settlementType": "2", **_JSON_MARKER},
)

# Security profile: ISIN, issuer and, for CEDEARs, the ticker and exchange of the underlying.
SECURITY_PROFILE = Endpoint(
    "bnown/fichatecnica/especies/general",
    "POST",
    "technical-details",
    {"symbol": "", **_JSON_MARKER},
)

_PANEL_BODY = {"excludeZeroPxAndQty": False, "T2": False, "T1": True, "T0": False, **_JSON_MARKER}

PANELS: dict[str, Endpoint] = {
    name: Endpoint(name, "POST", "renta-variable", _PANEL_BODY)
    for name in ("leading-equity", "general-equity", "cedears", "etf")
}

SEARCH = Endpoint(
    "instruments-for-header-search", "POST", "dashboard", {"value": "", **_JSON_MARKER}
)
MARKET_OPEN = Endpoint("market-open", "GET", "dashboard")
