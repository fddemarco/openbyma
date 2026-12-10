"""BYMA Open Data (open.bymadata.com.ar): about 20 minutes delayed, no authentication."""

from app.etl.sources.byma import endpoints
from app.etl.sources.byma.client import BymaApi, BymaAPIError, BymaClient
from app.etl.sources.byma.models import (
    Candle,
    CandleBatch,
    HistoryPayload,
    Instrument,
    MarketRow,
    SearchMatch,
    SecurityProfile,
    snake_case,
)
from app.etl.sources.byma.names import InstrumentName, NameLoader
from app.etl.sources.byma.settlement import Settlement, Ticker
from app.etl.sources.byma.source import (
    MAX_HISTORY_DAYS,
    RESOLUTIONS,
    CandleSeriesLoader,
    byma_candles_source,
    first_load_start,
    format_days,
)


def search(query: str) -> list[SearchMatch]:
    """Look up instruments by ticker or name (max 10 matches)."""
    return BymaClient().search(query)


__all__ = [
    "MAX_HISTORY_DAYS",
    "RESOLUTIONS",
    "BymaAPIError",
    "BymaApi",
    "BymaClient",
    "Candle",
    "CandleBatch",
    "CandleSeriesLoader",
    "HistoryPayload",
    "Instrument",
    "InstrumentName",
    "MarketRow",
    "NameLoader",
    "SearchMatch",
    "SecurityProfile",
    "Settlement",
    "Ticker",
    "byma_candles_source",
    "endpoints",
    "first_load_start",
    "format_days",
    "search",
    "snake_case",
]
