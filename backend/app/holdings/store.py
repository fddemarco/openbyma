"""Holdings, trades and the policy in the app database (SQLite locally, Neon in production)."""

import logging

import pydantic
import sqlmodel

from app import models
from app.holdings import policy

log = logging.getLogger(__name__)


class Book(pydantic.BaseModel):
    """Everything the portfolio rules need from the app database."""

    policy: policy.Policy
    holdings: list[models.HoldingRead]
    trades: list[models.TradeRead]


class PolicyStore:
    def __init__(self, session: sqlmodel.Session) -> None:
        self.session = session

    def row(self) -> models.PortfolioPolicyRow | None:
        return self.session.exec(sqlmodel.select(models.PortfolioPolicyRow)).first()

    def load(self) -> policy.Policy:
        row = self.row()
        if row is None:
            return policy.Policy()
        try:
            return policy.Policy.model_validate(row.policy)
        except pydantic.ValidationError as error:
            log.warning("The saved investment policy is invalid, using the defaults: %s", error)
            return policy.Policy()

    def save(self, spec: policy.Policy) -> policy.Policy:
        row = self.row() or models.PortfolioPolicyRow()
        row.policy = spec.model_dump(mode="json")
        row.updated_at = models.utcnow()
        self.session.add(row)
        self.session.commit()
        return spec


def load_book(session: sqlmodel.Session) -> Book:
    holdings = session.exec(
        sqlmodel.select(models.Holding).order_by(sqlmodel.col(models.Holding.id))
    ).all()
    trades = session.exec(
        sqlmodel.select(models.Trade).order_by(
            sqlmodel.col(models.Trade.trade_date), sqlmodel.col(models.Trade.id)
        )
    ).all()
    return Book(
        policy=PolicyStore(session).load(),
        holdings=[models.HoldingRead.model_validate(row) for row in holdings],
        trades=[models.TradeRead.model_validate(row) for row in trades],
    )
