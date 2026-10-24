"""BYMA Open Data (open.bymadata.com.ar) dlt sources. ~20 min delayed, no auth."""

from app.etl.sources.byma.client import BymaClient
from app.etl.sources.byma.source import byma_candles_source, byma_snapshots_source


def search(query: str) -> list[dict]:
    """Look up instruments by ticker or name (max 10 matches)."""
    return BymaClient().search(query)


__all__ = ["BymaClient", "byma_candles_source", "byma_snapshots_source", "search"]
