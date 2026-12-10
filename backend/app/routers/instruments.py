"""My instruments: holdings, traded and watched instruments, their results and alerts."""

import fastapi
import pydantic
import sqlmodel

from app import alerts, db, instruments, models, warehouse

router = fastapi.APIRouter(prefix="/instruments", tags=["instruments"])

HISTORY_DAYS = 365


class TrackedSymbol(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    market: models.Market
    held: bool = pydantic.Field(description="A holding (watched ones may also be held)")
    watched_id: int | None = pydantic.Field(description="Watchlist row, to remove it")


@router.get("")
def overview(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> instruments.Overview:
    return alerts.tracker_for(session, store).overview()


@router.get("/tracked")
def tracked(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[TrackedSymbol]:
    """The symbols on My instruments, without prices (for watch buttons and filters)."""
    return [
        TrackedSymbol(
            symbol=item.symbol,
            market=item.market,
            held=item.holding is not None,
            watched_id=item.watched.id if item.watched else None,
        )
        for item in alerts.tracker_for(session, store).tracked()
    ]


@router.post("/watch", status_code=201)
def watch(
    body: models.WatchedInstrumentCreate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> models.WatchedInstrumentRead:
    """Add an instrument to My instruments (or update its note)."""
    if not body.symbol.strip():
        raise fastapi.HTTPException(422, "Enter a ticker")
    return instruments.WatchlistStore(session).add(body)


@router.delete("/watch/{watched_id}", status_code=204)
def unwatch(watched_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)) -> None:
    if not instruments.WatchlistStore(session).delete(watched_id):
        raise fastapi.HTTPException(404, f"No watched instrument {watched_id}")


@router.get("/{symbol}")
def instrument_summary(
    symbol: str,
    market: models.Market | None = None,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> instruments.InstrumentSummary:
    """The Summary tab: latest readings, position, results over time, trades and alerts.
    Alerts of the last year."""
    tracker = alerts.tracker_for(session, store, recent_days=HISTORY_DAYS)
    return tracker.summary(symbol.strip().upper(), market)
