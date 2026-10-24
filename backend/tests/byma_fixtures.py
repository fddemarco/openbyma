"""Helpers for the BYMA fixtures (copied from carvalab/openbymadata, MIT; see
tests/fixtures/byma/LICENSE-openbymadata)."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import responses

from app.etl.sources.byma import endpoints as ep

FIXTURES = Path(__file__).parent / "fixtures" / "byma"


def load(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def fixture_name(path: str) -> str:
    """Fixture file name for an endpoint path (``/`` replaced by ``_``)."""
    return path.replace("/", "_")


PREFIX = ep.BASE_URL + ep.API_PREFIX
DAILY = load(fixture_name(ep.HISTORY.path))  # 5 bars, 2026-09-16 .. 2026-09-22


class FakeByma:
    """Serves fixtures; history answers only bars inside the requested range."""

    def __init__(self, rsps: responses.RequestsMock, market_open: bool = True) -> None:
        self.history_calls: list[dict[str, str]] = []
        self.intraday_ts: list[int] = []
        self.daily: dict[str, list] = {k: list(DAILY[k]) for k in "tohlcv"}
        rsps.add_callback(responses.GET, PREFIX + ep.HISTORY.path, callback=self._history)
        rsps.add_callback(responses.GET, PREFIX + ep.INDEX_HISTORY.path, callback=self._history)
        rsps.get(PREFIX + ep.MARKET_OPEN.path, json=market_open)
        rsps.post(PREFIX + ep.QUOTE.path, json=load(fixture_name(ep.QUOTE.path)))
        for panel in ep.PANELS:
            rsps.post(PREFIX + panel, json=load(panel))

    def _history(self, request):
        q = {k: v[0] for k, v in parse_qs(urlparse(request.url).query).items()}
        self.history_calls.append(q)
        frm, to = int(q["from"]), int(q["to"])
        if q["resolution"] == "D":
            series = {k: self.daily[k] for k in "tohlcv"}
        else:
            n = len(self.intraday_ts)
            series = {"t": self.intraday_ts, **{k: [100] * n for k in "ohlcv"}}
        keep = [i for i, t in enumerate(series["t"]) if frm <= t <= to]
        if not keep:
            return 200, {}, json.dumps({"s": "no_data"})
        body = {"s": "ok", **{k: [v[i] for i in keep] for k, v in series.items()}}
        return 200, {}, json.dumps(body)
