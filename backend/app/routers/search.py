"""Prefix search over the instruments BYMA lists (ticker today; company and local ticker later)."""

import fastapi
import pydantic

from app import models, warehouse

router = fastapi.APIRouter(prefix="/search", tags=["search"])

INSTRUMENTS = ("byma", "instruments")
INDICATORS = ("analytics", "indicators")


class SearchResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    settlement: str
    panel: str | None
    currency: str | None
    security_type: str | None
    # Not loaded yet: the company name and, for CEDEARs, the ticker on its home exchange.
    name: str | None = None
    local_symbol: str | None = None
    matched: str  # which field matched the prefix: symbol, name or local_symbol
    has_indicators: bool


@router.get("")
def search(
    q: str = fastapi.Query(min_length=1, max_length=40),
    settlement: str = "24HS",
    limit: int = fastapi.Query(10, ge=1, le=50),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[SearchResult]:
    """Instruments whose ticker starts with ``q`` (case-insensitive), shortest first."""
    has_instruments = INSTRUMENTS[1] in store.tables(INSTRUMENTS[0])
    has_indicators = INDICATORS[1] in store.tables(INDICATORS[0])
    if not has_instruments and not has_indicators:
        return []
    instruments, built = warehouse.quote(*INSTRUMENTS), warehouse.quote(*INDICATORS)
    # Listed instruments plus tickers that have indicators but left the panels.
    sources = [f"SELECT symbol, settlement FROM {instruments}"] if has_instruments else []
    if has_indicators:
        sources.append(f"SELECT DISTINCT symbol, settlement FROM {built}")
    details = (
        f"LEFT JOIN {instruments} AS instruments ON instruments.symbol = candidates.symbol "
        "AND instruments.settlement = candidates.settlement"
        if has_instruments
        else ""
    )
    columns = (
        "instruments.panel, instruments.currency, instruments.security_type"
        if has_instruments
        else "NULL AS panel, NULL AS currency, NULL AS security_type"
    )
    indicator_flag = (
        f"candidates.symbol IN (SELECT symbol FROM {built} "
        "WHERE settlement = candidates.settlement)"
        if has_indicators
        else "FALSE"
    )
    return store.rows(
        SearchResult,
        f"""
        SELECT candidates.symbol, candidates.settlement, {columns},
               'symbol' AS matched, {indicator_flag} AS has_indicators
        FROM ({" UNION ".join(sources)}) AS candidates
        {details}
        WHERE candidates.settlement = :settlement AND UPPER(candidates.symbol) LIKE :prefix
        ORDER BY LENGTH(candidates.symbol), candidates.symbol
        LIMIT :limit
        """,
        settlement=settlement,
        prefix=f"{escape_like(q.strip().upper())}%",
        limit=limit,
    )


def escape_like(text: str) -> str:
    """Tickers are letters and digits; drop LIKE wildcards a user might type."""
    return text.replace("%", "").replace("_", "")
