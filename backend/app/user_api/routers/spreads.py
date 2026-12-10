"""CEDEAR spreads: each CEDEAR's implied dollar rate, and its prices next to its US share.
Reads the mapping that the admin app keeps."""

import datetime

import fastapi
import sqlmodel

from app import cedears, db, market, models, warehouse

router = fastapi.APIRouter(prefix="/cedears", tags=["cedears"])


def all_mappings(session: sqlmodel.Session) -> list[models.CedearMapping]:
    return list(session.exec(sqlmodel.select(models.CedearMapping)).all())


@router.get("/spreads")
def spreads(
    day: datetime.date | None = None,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> cedears.SpreadTable:
    """Implied CCL of every priced CEDEAR on ``day`` (default: the latest day both markets
    traded), its gap to the median, and the MEP line's premium, cheapest first."""
    builder = cedears.SpreadBuilder(store)
    return builder.table(all_mappings(session), market.as_date(day) if day else None)


@router.get("/compare/{byma_symbol}")
def compare(
    byma_symbol: str,
    days: int = fastapi.Query(365, ge=5, le=3650),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> cedears.Comparison:
    """A CEDEAR's BYMA prices next to its US share over the last ``days`` days."""
    query = sqlmodel.select(models.CedearMapping).where(
        models.CedearMapping.byma_symbol == byma_symbol.upper()
    )
    row = session.exec(query).first()
    if row is None:
        raise fastapi.HTTPException(404, f"{byma_symbol.upper()} is not a mapped CEDEAR")
    since = market.BYMA.today().subtract(days=days)
    return cedears.SpreadBuilder(store).compare(row, since)
