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
    def __init__(self, session: sqlmodel.Session, user_id: int) -> None:
        self.session = session
        self.user_id = user_id

    def row(self) -> models.PortfolioPolicyRow | None:
        query = sqlmodel.select(models.PortfolioPolicyRow).where(
            models.PortfolioPolicyRow.user_id == self.user_id
        )
        return self.session.exec(query).first()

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
        row = self.row() or models.PortfolioPolicyRow(user_id=self.user_id)
        row.policy = spec.model_dump(mode="json")
        row.updated_at = models.utcnow()
        self.session.add(row)
        self.session.commit()
        return spec


def load_book(session: sqlmodel.Session, user_id: int) -> Book:
    """One user's holdings, trades and policy."""
    holdings = session.exec(
        sqlmodel.select(models.Holding)
        .where(models.Holding.user_id == user_id)
        .order_by(sqlmodel.col(models.Holding.id))
    ).all()
    trades = session.exec(
        sqlmodel.select(models.Trade)
        .where(models.Trade.user_id == user_id)
        .order_by(sqlmodel.col(models.Trade.trade_date), sqlmodel.col(models.Trade.id))
    ).all()
    return Book(
        policy=PolicyStore(session, user_id).load(),
        holdings=[models.HoldingRead.model_validate(row) for row in holdings],
        trades=[models.TradeRead.model_validate(row) for row in trades],
    )


def held_us_symbols(session: sqlmodel.Session) -> list[str]:
    """US tickers anyone holds, and every user's benchmark: what the Yahoo load must price.
    Symbols only, so the loads never read anyone's positions."""
    held = session.exec(
        sqlmodel.select(models.Holding.symbol)
        .where(models.Holding.kind == models.HoldingKind.us)
        .distinct()
    ).all()
    benchmarks = [
        PolicyStore(session, user_id).load().benchmark
        for user_id in session.exec(
            sqlmodel.select(models.PortfolioPolicyRow.user_id).distinct()
        ).all()
        if user_id is not None
    ]
    default = policy.Policy().benchmark
    return list(dict.fromkeys([*sorted(held), default, *benchmarks]))
