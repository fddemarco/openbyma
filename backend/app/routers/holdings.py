"""The user's holdings, trades and investment policy, and the review of them."""

import fastapi
import pendulum
import sqlmodel

from app import db, holdings, market, models, summary, warehouse

router = fastapi.APIRouter(prefix="/holdings", tags=["holdings"])


def get_today() -> pendulum.Date:
    """Today in Buenos Aires; tests override it."""
    return market.BYMA.today()


def get_row[T: sqlmodel.SQLModel](session: sqlmodel.Session, model: type[T], row_id: int) -> T:
    row = session.get(model, row_id)
    if row is None:
        raise fastapi.HTTPException(404, f"No {model.__name__.lower()} {row_id}")
    return row


@router.get("")
def list_holdings(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.HoldingRead]:
    return holdings.load_book(session).holdings


@router.post("", status_code=201)
def create_holding(
    body: models.HoldingCreate, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> models.HoldingRead:
    row = models.Holding.model_validate(body)
    row.symbol = row.symbol.strip().upper()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.HoldingRead.model_validate(row)


@router.get("/trades")
def list_trades(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.TradeRead]:
    return holdings.load_book(session).trades


@router.post("/trades", status_code=201)
def create_trade(
    body: models.TradeCreate, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> models.TradeRead:
    row = models.Trade.model_validate(body)
    row.symbol = row.symbol.strip().upper()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.TradeRead.model_validate(row)


@router.delete("/trades/{trade_id}", status_code=204)
def delete_trade(
    trade_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> None:
    session.delete(get_row(session, models.Trade, trade_id))
    session.commit()


@router.get("/policy")
def get_policy(session: sqlmodel.Session = fastapi.Depends(db.get_session)) -> holdings.Policy:
    return holdings.PolicyStore(session).load()


@router.put("/policy")
def save_policy(
    spec: holdings.Policy, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> holdings.Policy:
    return holdings.PolicyStore(session).save(spec)


@router.get("/review")
def review(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> holdings.Review:
    """The policy applied to the holdings, with the summary template's portfolio criteria."""
    mapping = list(session.exec(sqlmodel.select(models.CedearMapping)).all())
    thresholds = summary.TemplateStore(session).load().criteria.portfolio
    reviewer = holdings.PortfolioReviewer(store, mapping, today)
    return reviewer.review(holdings.load_book(session), thresholds)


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
) -> models.HoldingRead:
    row = get_row(session, models.Holding, holding_id)
    row.sqlmodel_update(body.model_dump())
    row.symbol = row.symbol.strip().upper()
    row.updated_at = models.utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return models.HoldingRead.model_validate(row)


@router.delete("/{holding_id}", status_code=204)
def delete_holding(
    holding_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> None:
    session.delete(get_row(session, models.Holding, holding_id))
    session.commit()
