"""The user's holdings, trades and investment policy, and the review of them."""

import fastapi
import pendulum
import sqlmodel

from app import db, holdings, market, models, summary, warehouse
from app.user_api import access

router = fastapi.APIRouter(prefix="/holdings", tags=["holdings"])


def get_today() -> pendulum.Date:
    """Today in Buenos Aires; tests override it."""
    return market.BYMA.today()


def get_row[T: models.Owned](
    session: sqlmodel.Session, model: type[T], row_id: int, user_id: int
) -> T:
    row = db.owned(session, model, row_id, user_id)
    if row is None:
        raise fastapi.HTTPException(404, f"No {model.__name__.lower()} {row_id}")
    return row


@router.get("")
def list_holdings(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> list[models.HoldingRead]:
    return holdings.load_book(session, user_id).holdings


@router.post("", status_code=201)
def create_holding(
    body: models.HoldingCreate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> models.HoldingRead:
    row = models.Holding.model_validate(body)
    row.user_id = user_id
    row.symbol = row.symbol.strip().upper()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.HoldingRead.model_validate(row)


@router.get("/trades")
def list_trades(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> list[models.TradeRead]:
    return holdings.load_book(session, user_id).trades


@router.post("/trades", status_code=201)
def create_trade(
    body: models.TradeCreate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> models.TradeRead:
    row = models.Trade.model_validate(body)
    row.user_id = user_id
    row.symbol = row.symbol.strip().upper()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.TradeRead.model_validate(row)


@router.delete("/trades/{trade_id}", status_code=204)
def delete_trade(
    trade_id: int,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> None:
    session.delete(get_row(session, models.Trade, trade_id, user_id))
    session.commit()


@router.get("/policy")
def get_policy(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> holdings.Policy:
    return holdings.PolicyStore(session, user_id).load()


@router.put("/policy")
def save_policy(
    spec: holdings.Policy,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> holdings.Policy:
    return holdings.PolicyStore(session, user_id).save(spec)


@router.get("/review")
def review(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> holdings.Review:
    """The policy applied to the holdings, with the summary template's portfolio criteria."""
    mapping = list(session.exec(sqlmodel.select(models.CedearMapping)).all())
    thresholds = summary.TemplateStore(session, user_id).load().criteria.portfolio
    reviewer = holdings.PortfolioReviewer(store, mapping, today)
    return reviewer.review(holdings.load_book(session, user_id), thresholds)


@router.get("/rules")
def rules() -> list[holdings.Rule]:
    """The portfolio rules of the weekly summary, with their logic and evidence."""
    return list(holdings.RULES)


# Last, so /policy and /trades are not read as a holding id.
@router.put("/{holding_id}")
def update_holding(
    holding_id: int,
    body: models.HoldingCreate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> models.HoldingRead:
    row = get_row(session, models.Holding, holding_id, user_id)
    row.sqlmodel_update(body.model_dump())
    row.symbol = row.symbol.strip().upper()
    row.updated_at = models.utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.HoldingRead.model_validate(row)


@router.delete("/{holding_id}", status_code=204)
def delete_holding(
    holding_id: int,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    user_id: int = fastapi.Depends(access.current_user_id),
) -> None:
    session.delete(get_row(session, models.Holding, holding_id, user_id))
    session.commit()
