"""Prefix search over the instruments BYMA lists: ticker, company name and, for CEDEARs,
the underlying's ticker on its home exchange."""

import fastapi
import pydantic

from app import models, warehouse

router = fastapi.APIRouter(prefix="/search", tags=["search"])

INSTRUMENTS = ("byma", "instruments")
INDICATORS = ("analytics", "indicators")
NAMES = ("byma", "instrument_names")


class SearchResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    settlement: str
    panel: str | None
    currency: str | None
    security_type: str | None
    name: str | None = None
    # For a CEDEAR, the underlying's ticker on its home exchange (``BRK/B``).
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
    """Instruments whose ticker, home-exchange ticker or a word of the company name starts
    with ``q`` (case-insensitive): ticker matches first, then shortest ticker first."""
    has_instruments = INSTRUMENTS[1] in store.tables(INSTRUMENTS[0])
    has_indicators = INDICATORS[1] in store.tables(INDICATORS[0])
    has_names = NAMES[1] in store.tables(NAMES[0])
    if not has_instruments and not has_indicators:
        return []
    instruments, built = warehouse.quote(*INSTRUMENTS), warehouse.quote(*INDICATORS)
    # Listed instruments plus tickers that have indicators but left the panels.
    sources = [f"SELECT symbol, settlement FROM {instruments}"] if has_instruments else []
    if has_indicators:
        sources.append(f"SELECT DISTINCT symbol, settlement FROM {built}")
    joins = []
    if has_instruments:
        joins.append(
            f"LEFT JOIN {instruments} AS instruments ON instruments.symbol = candidates.symbol "
            "AND instruments.settlement = candidates.settlement"
        )
    if has_names:
        joins.append(
            f"LEFT JOIN {warehouse.quote(*NAMES)} AS names ON names.symbol = candidates.symbol"
        )
    columns = (
        "instruments.panel, instruments.currency, instruments.security_type"
        if has_instruments
        else "NULL AS panel, NULL AS currency, NULL AS security_type"
    )
    name, local_symbol = ("names.name", "names.home_symbol") if has_names else ("NULL", "NULL")
    indicator_flag = (
        f"candidates.symbol IN (SELECT symbol FROM {built} "
        "WHERE settlement = candidates.settlement)"
        if has_indicators
        else "FALSE"
    )
    matched = (
        "CASE WHEN UPPER(candidates.symbol) LIKE :prefix THEN 'symbol' "
        f"WHEN UPPER({local_symbol}) LIKE :prefix THEN 'local_symbol' "
        f"WHEN UPPER({name}) LIKE :prefix OR UPPER({name}) LIKE :word_prefix THEN 'name' END"
    )
    prefix = escape_like(q.strip().upper())
    return store.rows(
        SearchResult,
        f"""
        SELECT symbol, settlement, panel, currency, security_type, name, local_symbol,
               matched, has_indicators
        FROM (
            SELECT candidates.symbol, candidates.settlement, {columns},
                   {name} AS name, {local_symbol} AS local_symbol,
                   {matched} AS matched, {indicator_flag} AS has_indicators
            FROM ({" UNION ".join(sources)}) AS candidates
            {" ".join(joins)}
            WHERE candidates.settlement = :settlement
        ) AS found
        WHERE matched IS NOT NULL
        ORDER BY CASE matched WHEN 'symbol' THEN 0 WHEN 'local_symbol' THEN 1 ELSE 2 END,
                 LENGTH(symbol), symbol
        LIMIT :limit
        """,
        settlement=settlement,
        prefix=f"{prefix}%",
        word_prefix=f"% {prefix}%",
        limit=limit,
    )


def escape_like(text: str) -> str:
    """Drop the LIKE wildcards a user might type: tickers and names hold neither."""
    return text.replace("%", "").replace("_", "")
