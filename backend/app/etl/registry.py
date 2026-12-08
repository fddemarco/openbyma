"""Registry of available dlt sources.

A ``Pipeline`` row in SQLite references a source by its key here; its
``params`` dict is passed to the factory as keyword arguments.
"""

from collections.abc import Callable
from typing import Any

from app.etl.sources import (
    byma_candles_source,
    example_source,
    indicators_source,
    yahoo_market_source,
)

SOURCES: dict[str, Callable[..., Any]] = {
    "example": example_source,
    "byma_candles": byma_candles_source,
    "indicators": indicators_source,
    "yahoo_market": yahoo_market_source,
}


def get_source(key: str, params: dict[str, Any]) -> Any:
    try:
        factory = SOURCES[key]
    except KeyError:
        raise ValueError(f"Unknown source {key!r}. Available: {sorted(SOURCES)}") from None
    return factory(**params)


# Sources that take ``recover_from`` / ``recover_to`` (ISO dates) to reload a range.
RECOVERABLE = frozenset({"byma_candles", "yahoo_market"})
