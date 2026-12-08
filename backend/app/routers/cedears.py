"""The CEDEAR -> US ticker mapping: list, edit, and sync it from the loaded data."""

import datetime

import fastapi
import sqlmodel

from app import cedears, db, market, models, warehouse
from app.etl.sources import byma

router = fastapi.APIRouter(prefix="/cedears", tags=["cedears"])


def find(session: sqlmodel.Session, byma_symbol: str) -> models.CedearMapping | None:
    query = sqlmodel.select(models.CedearMapping).where(
        models.CedearMapping.byma_symbol == byma_symbol.upper()
    )
    return session.exec(query).first()


@router.get("/mapping")
def list_mapping(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.CedearMappingRead]:
    query = sqlmodel.select(models.CedearMapping).order_by(
        sqlmodel.col(models.CedearMapping.byma_symbol)
    )
    return [models.CedearMappingRead.model_validate(row) for row in session.exec(query).all()]


@router.put("/mapping/{byma_symbol}")
def set_mapping(
    byma_symbol: str,
    body: models.CedearMappingUpdate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> models.CedearMappingRead:
    """Create or edit a mapping by hand; syncs never change it afterwards."""
    row = find(session, byma_symbol) or models.CedearMapping(
        byma_symbol=byma_symbol.upper(), us_symbol=body.us_symbol
    )
    row.us_symbol = body.us_symbol.strip().upper()
    row.ratio = body.ratio
    row.ratio_estimated = body.ratio_estimated
    row.origin = models.MappingOrigin.manual
    row.updated_at = models.utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.CedearMappingRead.model_validate(row)


@router.delete("/mapping/{byma_symbol}", status_code=204)
def delete_mapping(
    byma_symbol: str, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> None:
    row = find(session, byma_symbol)
    if row is None:
        raise fastapi.HTTPException(404, "No mapping for this CEDEAR")
    session.delete(row)
    session.commit()


def get_profiles() -> cedears.ProfileLookup | None:
    """BYMA's security profile lookup (tests override it)."""
    return byma.BymaClient().security_profile


@router.post("/mapping/sync")
def sync_mapping(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    profiles: cedears.ProfileLookup | None = fastapi.Depends(get_profiles),
) -> cedears.SyncReport:
    """Add every CEDEAR listed on BYMA with its US ticker (from BYMA's security profile)
    and infer ratios from prices.

    Needs ``byma-candles`` to have loaded the ``cedears`` panel; ratios also
    need the ``D`` lines' candles and the Yahoo candles. The first sync looks
    up every CEDEAR on BYMA (a few minutes); later ones only new CEDEARs.
    """
    return cedears.CedearMapper(store, session, profiles).sync()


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
    row = find(session, byma_symbol)
    if row is None:
        raise fastapi.HTTPException(404, f"{byma_symbol.upper()} is not a mapped CEDEAR")
    since = market.BYMA.today().subtract(days=days)
    return cedears.SpreadBuilder(store).compare(row, since)
