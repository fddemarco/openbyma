"""My instruments: holdings, traded and watched instruments, their results and alerts."""

import fastapi
import pydantic
import sqlmodel

from app import alerts, db, instruments, models, warehouse
from app.user_api import access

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
    user_id: int = fastapi.Depends(access.current_user_id),
) -> instruments.Overview:
    return alerts.tracker_for(session, store, user_id).overview()


@router.get("/tracked")
def tracked(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> list[TrackedSymbol]:
    """The symbols on My instruments, without prices (for watch buttons and filters)."""
    return [
        TrackedSymbol(
            symbol=item.symbol,
            market=item.market,
            held=item.holding is not None,
            watched_id=item.watched.id if item.watched else None,
        )
        for item in alerts.tracker_for(session, store, user_id).tracked()
    ]


@router.post("/watch", status_code=201)
def watch(
    body: models.WatchedInstrumentCreate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> models.WatchedInstrumentRead:
    """Add an instrument to My instruments (or update its note)."""
    if not body.symbol.strip():
        raise fastapi.HTTPException(422, "Enter a ticker")
    return instruments.WatchlistStore(session, user_id).add(body)


@router.delete("/watch/{watched_id}", status_code=204)
def unwatch(
    watched_id: int,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> None:
    if not instruments.WatchlistStore(session, user_id).delete(watched_id):
        raise fastapi.HTTPException(404, f"No watched instrument {watched_id}")


@router.get("/{symbol}")
def instrument_summary(
    symbol: str,
    market: models.Market | None = None,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> instruments.InstrumentSummary:
    """The Summary tab: latest readings, position, results over time, trades and alerts.
    Alerts of the last year."""
    tracker = alerts.tracker_for(session, store, user_id, recent_days=HISTORY_DAYS)
    return tracker.summary(symbol.strip().upper(), market)
