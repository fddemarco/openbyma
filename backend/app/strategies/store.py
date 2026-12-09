"""The predefined strategies plus the user's own, stored in the app database."""

import logging

import pydantic
import sqlmodel

from app import models
from app.strategies import catalog, spec

log = logging.getLogger(__name__)


class StrategyStore:
    def __init__(self, session: sqlmodel.Session) -> None:
        self.session = session

    def row(self, key: str) -> models.StrategyRow | None:
        query = sqlmodel.select(models.StrategyRow).where(models.StrategyRow.key == key)
        return self.session.exec(query).first()

    def custom(self) -> list[spec.InvestmentStrategy]:
        rows = self.session.exec(
            sqlmodel.select(models.StrategyRow).order_by(sqlmodel.col(models.StrategyRow.id))
        ).all()
        found: list[spec.InvestmentStrategy] = []
        for row in rows:
            try:
                found.append(spec.InvestmentStrategy.model_validate(row.strategy))
            except pydantic.ValidationError as error:
                log.warning("Strategy %r is invalid and was skipped: %s", row.key, error)
        return found

    def all(self) -> list[spec.InvestmentStrategy]:
        return [*catalog.BUILTIN, *self.custom()]

    def get(self, key: str) -> spec.InvestmentStrategy | None:
        return next((strategy for strategy in self.all() if strategy.key == key), None)

    def save(self, strategy: spec.InvestmentStrategy) -> spec.InvestmentStrategy:
        """Create or replace a custom strategy; built-in keys are refused by the caller."""
        saved = strategy.model_copy(update={"builtin": False})
        row = self.row(strategy.key) or models.StrategyRow(key=strategy.key)
        row.strategy = saved.model_dump(mode="json")
        row.updated_at = models.utcnow()
        self.session.add(row)
        self.session.commit()
        return saved

    def delete(self, key: str) -> bool:
        row = self.row(key)
        if row is None:
            return False
        self.session.delete(row)
        self.session.commit()
        return True
