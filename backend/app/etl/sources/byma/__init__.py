"""BYMA Open Data (open.bymadata.com.ar): about 20 minutes delayed, no authentication."""

from app.etl.sources.byma import endpoints
from app.etl.sources.byma.client import BymaApi, BymaAPIError, BymaClient
from app.etl.sources.byma.models import (
    Candle,
    CandleBatch,
    HistoryPayload,
    Instrument,
    MarketRow,
    PanelSnapshot,
    QuoteSnapshot,
    SearchMatch,
    snake_case,
)
from app.etl.sources.byma.settlement import Settlement, Ticker
from app.etl.sources.byma.source import (
    MAX_HISTORY_DAYS,
    RESOLUTIONS,
    CandleSeriesLoader,
    SnapshotReader,
    byma_candles_source,
    byma_snapshots_source,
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
    "MarketRow",
    "PanelSnapshot",
    "QuoteSnapshot",
    "SearchMatch",
    "Settlement",
    "SnapshotReader",
    "Ticker",
    "byma_candles_source",
    "byma_snapshots_source",
    "endpoints",
    "first_load_start",
    "format_days",
    "search",
    "snake_case",
]
