"""Registry of available dlt sources.

A ``Pipeline`` row in SQLite references a source by its key here; its
``params`` dict is passed to the factory as keyword arguments.
"""

from collections.abc import Callable
from typing import Any

from app.etl import sources

SOURCES: dict[str, Callable[..., Any]] = {
    "byma_candles": sources.byma_candles_source,
    "indicators": sources.indicators_source,
    "yahoo_market": sources.yahoo_market_source,
}


def get_source(key: str, params: dict[str, Any]) -> Any:
    try:
        factory = SOURCES[key]
    except KeyError:
        raise ValueError(f"Unknown source {key!r}. Available: {sorted(SOURCES)}") from None
    return factory(**params)


# Sources that take ``recover_from`` / ``recover_to`` (ISO dates) to reload a range.
RECOVERABLE = frozenset({"byma_candles", "yahoo_market"})
