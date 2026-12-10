"""Helpers for the BYMA fixtures (copied from carvalab/openbymadata, MIT; see
tests/fixtures/byma/LICENSE-openbymadata)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import dlt
import responses
from requests import PreparedRequest

from app.etl.sources.byma import endpoints

# A test fixture returning a fresh dlt pipeline on a temp DuckDB file.
PipelineFactory = Callable[..., dlt.Pipeline]

FIXTURES = Path(__file__).parent / "fixtures" / "byma"


def load(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def fixture_name(path: str) -> str:
    """Fixture file name for an endpoint path (``/`` replaced by ``_``)."""
    return path.replace("/", "_")


PREFIX = endpoints.BASE_URL + endpoints.API_PREFIX
DAILY = load(fixture_name(endpoints.HISTORY.path))  # 5 bars, 2026-09-16 .. 2026-09-22

# Names of some fixture tickers, shaped like BYMA's security profile.
PROFILES = {
    "BMA": {"denominacion": "BANCO MACRO S.A.", "simboloMercado": "BMA", "mercadoOrigen": "BYMA"},
    "BBAR": {
        "denominacion": "BBVA ARGENTINA S.A.",
        "simboloMercado": "BBAR",
        "mercadoOrigen": "BYMA",
    },
    "AAL": {
        "denominacion": "AMERICAN AIRLINES GROUP INC.",
        "simboloMercado": "AAL",
        "mercadoOrigen": "NASDAQ",
    },
}


class FakeByma:
    """Serves fixtures; history answers only bars inside the requested range."""

    def __init__(self, api_mock: responses.RequestsMock, market_open: bool = True) -> None:
        self.history_calls: list[dict[str, str]] = []
        self.intraday_ts: list[int] = []
        self.daily: dict[str, list[float]] = {k: list(DAILY[k]) for k in "tohlcv"}
        # Daily bars per bare symbol ("GGAL"); symbols not listed get `daily`.
        self.daily_by_symbol: dict[str, dict[str, list[float]]] = {}
        self.failing: dict[str, int] = {}  # history symbol -> HTTP status to answer
        # Security profiles per ticker (``denominacion``, ``simboloMercado`` ...); others get none.
        self.profiles: dict[str, dict[str, str]] = dict(PROFILES)
        self.profile_calls: list[str] = []
        self.failing_profiles: set[str] = set()  # tickers whose profile answers HTTP 400
        api_mock.add_callback(
            responses.GET, PREFIX + endpoints.HISTORY.path, callback=self._history
        )
        api_mock.add_callback(
            responses.GET, PREFIX + endpoints.INDEX_HISTORY.path, callback=self._history
        )
        api_mock.get(PREFIX + endpoints.MARKET_OPEN.path, json=market_open)
        api_mock.add_callback(
            responses.POST, PREFIX + endpoints.SECURITY_PROFILE.path, callback=self._profile
        )
        for panel in endpoints.PANELS:
            api_mock.post(PREFIX + panel, json=load(panel))

    def _profile(self, request: PreparedRequest) -> tuple[int, dict[str, str], str]:
        symbol = json.loads(request.body or "{}")["symbol"]
        self.profile_calls.append(symbol)
        if symbol in self.failing_profiles:
            return 400, {}, "bad request"
        profile = self.profiles.get(symbol)
        return 200, {}, json.dumps({"data": [profile] if profile else []})

    def _history(self, request: PreparedRequest) -> tuple[int, dict[str, str], str]:
        url = urlparse(request.url or "")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.history_calls.append(query)
        if query["symbol"] in self.failing:
            return self.failing[query["symbol"]], {}, "<html>unavailable</html>"
        window_start, window_end = int(query["from"]), int(query["to"])
        if query["resolution"] == "D":
            daily = self.daily_by_symbol.get(query["symbol"].split()[0], self.daily)
            series = {k: daily[k] for k in "tohlcv"}
        else:
            count = len(self.intraday_ts)
            series = {"t": self.intraday_ts, **{k: [100] * count for k in "ohlcv"}}
        keep = [i for i, t in enumerate(series["t"]) if window_start <= t <= window_end]
        if not keep:
            return 200, {}, json.dumps({"s": "no_data"})
        body = {"s": "ok", **{k: [v[i] for i in keep] for k, v in series.items()}}
        return 200, {}, json.dumps(body)
