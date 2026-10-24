"""Thin HTTP layer for the BYMA Open Data website backend.

Uses dlt's retrying requests client (connection errors, timeouts, 429 and 5xx
are retried with exponential backoff). TLS verification stays on.
"""

import threading
import time
from typing import Any

from dlt.sources.helpers.requests import Client

from app.etl.sources.byma.endpoints import API_PREFIX, BASE_URL, MARKET_OPEN, SEARCH, Endpoint

# Browser-like headers, copied from carvalab/openbymadata internal/api/client.go.
BROWSER_HEADERS = {
    "Connection": "keep-alive",
    "sec-ch-ua": '" Not A;Brand";v="99", "Chromium";v="96", "Google Chrome";v="96"',
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "sec-ch-ua-mobile": "?0",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/96.0.4664.93 Safari/537.36"
    ),
    "sec-ch-ua-platform": '"Windows"',
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
    "Accept-Language": "es-US,es-419;q=0.9,es;q=0.8,en;q=0.7",
}


class BymaAPIError(RuntimeError):
    def __init__(self, path: str, status: int, body: str) -> None:
        self.path, self.status, self.body = path, status, body
        msg = f"BYMA {path} returned HTTP {status}: {body[:500]}"
        if status == 400:
            msg += f"\nHint: check the Options header registered for {path!r} in endpoints.py."
        super().__init__(msg)


def unwrap(payload: Any) -> Any:
    """Accept ``{"data": [...]}``, a bare list, or a bare scalar."""
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


class BymaClient:
    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout: float = 20,
        delay: float = 0.2,
        max_attempts: int = 5,
        backoff_factor: float = 1,
        max_concurrency: int = 4,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.delay = delay
        self.session = Client(
            request_timeout=timeout,
            raise_for_status=False,
            request_max_attempts=max_attempts,
            request_backoff_factor=backoff_factor,
        ).session
        self.session.headers.update(
            BROWSER_HEADERS, Origin=self.base_url, Referer=self.base_url + "/"
        )
        self._lock = threading.Lock()
        # Caps in-flight requests when parallelized resources share this client.
        self._slots = threading.BoundedSemaphore(max_concurrency)
        self._last_call = 0.0

    def url(self, endpoint: Endpoint) -> str:
        return self.base_url + API_PREFIX + endpoint.path

    def _throttle(self) -> None:
        # Politeness delay between calls, shared across worker threads.
        with self._lock:
            wait = self._last_call + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def call(
        self,
        endpoint: Endpoint,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> Any:
        headers = {"Options": endpoint.options_header} if endpoint.options_header else {}
        json_body = None
        if endpoint.method == "POST":
            json_body = {**(endpoint.default_body or {}), **(body or {})}
        with self._slots:
            self._throttle()
            resp = self.session.request(
                endpoint.method, self.url(endpoint), params=params, json=json_body, headers=headers
            )
        if not 200 <= resp.status_code < 300:
            raise BymaAPIError(endpoint.path, resp.status_code, resp.text)
        return unwrap(resp.json())

    def market_open(self) -> bool:
        return bool(self.call(MARKET_OPEN))

    def search(self, query: str) -> list[dict[str, Any]]:
        """Interactive instrument lookup (max 10 matches)."""
        return self.call(SEARCH, body={"value": query}) or []
