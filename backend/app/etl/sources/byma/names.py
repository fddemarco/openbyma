"""Company names of the listed instruments, from BYMA's security profile.

BYMA's panels carry no names, so each pesos-line ticker is looked up once in
``bnown/fichatecnica/especies/general`` (one call per ticker). The tickers
already looked up are kept in the resource state, so only new listings cost a
call on later runs. For a CEDEAR the profile also names the underlying's
ticker on its home exchange (``home_symbol``, e.g. ``BRK/B``).
"""

import concurrent.futures
import logging
from collections.abc import Iterator, Sequence
from typing import Any, Protocol

import dlt
import pydantic

from app.etl.sources.byma import models

log = logging.getLogger(__name__)

LOOKED_UP_STATE_KEY = "looked_up"
PESOS = "ARS"


class ProfileApi(Protocol):
    def panel(self, name: str) -> list[models.MarketRow]: ...

    def security_profile(self, symbol: str) -> models.SecurityProfile | None: ...


class InstrumentName(pydantic.BaseModel):
    """A row of ``byma.instrument_names``."""

    symbol: str
    name: str | None = None
    home_symbol: str | None = None
    home_market: str | None = None

    @classmethod
    def of(cls, symbol: str, profile: models.SecurityProfile | None) -> "InstrumentName":
        if profile is None:
            return cls(symbol=symbol)
        home = profile.market_symbol
        return cls(
            symbol=symbol,
            name=clean(profile.name),
            home_symbol=home if home and home != symbol else None,
            home_market=clean(profile.origin_market),
        )

    def row(self) -> dict[str, Any]:
        return self.model_dump()


def clean(text: str | None) -> str | None:
    stripped = (text or "").strip()
    return stripped or None


def pesos_symbols(client: ProfileApi, panels: Sequence[str]) -> list[str]:
    """Pesos-line tickers of ``panels``: the dollar lines (``D``, ``C``) share their name."""
    found = {
        row.symbol: None
        for panel in panels
        for row in client.panel(panel)
        if row.currency in (None, PESOS)
    }
    return list(found)


class NameLoader:
    """Looks up the names of tickers not seen before, a few calls at a time."""

    def __init__(self, client: ProfileApi, panels: Sequence[str], workers: int = 4) -> None:
        self.client = client
        self.panels = panels
        self.workers = workers

    def lookup(self, symbol: str) -> InstrumentName | None:
        """The ticker's name row, or ``None`` when the call failed (retried next run)."""
        try:
            return InstrumentName.of(symbol, self.client.security_profile(symbol))
        except Exception as error:  # a missing name must never fail the candle load
            log.debug("BYMA profile of %s failed: %s", symbol, error)
            return None

    def fetch(self, looked_up: Sequence[str]) -> tuple[list[InstrumentName], list[str]]:
        """Rows for the tickers not in ``looked_up``, and the tickers that failed."""
        known = set(looked_up)
        pending = [
            symbol for symbol in pesos_symbols(self.client, self.panels) if symbol not in known
        ]
        if not pending:
            return [], []
        log.info("Looking up the names of %d new BYMA tickers", len(pending))
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers) as pool:
            results = list(pool.map(self.lookup, pending))
        rows = [row for row in results if row is not None]
        failed = [symbol for symbol, row in zip(pending, results, strict=True) if row is None]
        if failed:
            log.info("No name yet for %d tickers (BYMA errors); retried next run", len(failed))
        return rows, failed

    def resource(self) -> dlt.sources.DltResource:
        @dlt.resource(
            name="instrument_names",
            write_disposition="merge",
            primary_key="symbol",
            columns={
                "name": {"data_type": "text"},
                "home_symbol": {"data_type": "text"},
                "home_market": {"data_type": "text"},
            },
        )
        def instrument_names() -> Iterator[list[dict[str, Any]]]:
            state = dlt.current.resource_state()
            looked_up: list[str] = state.setdefault(LOOKED_UP_STATE_KEY, [])
            rows, _ = self.fetch(looked_up)
            if rows:
                yield [row.row() for row in rows]
                looked_up.extend(row.symbol for row in rows)

        return instrument_names
