"""The predefined strategies plus the user's own, stored in the app database."""

import logging
from collections.abc import Callable, Mapping

import pendulum
import pydantic
import sqlmodel

from app import market, models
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


class TrialStore:
    """Every distinct set of rules backtested, predefined strategies included."""

    def __init__(self, session: sqlmodel.Session) -> None:
        self.session = session

    def fingerprints(self) -> set[str]:
        rows = self.session.exec(sqlmodel.select(models.StrategyTrialRow)).all()
        return {row.fingerprint for row in rows}

    def record(self, *tried: spec.InvestmentStrategy) -> None:
        known = self.fingerprints()
        for strategy in tried:
            found = spec.fingerprint(strategy)
            if found not in known:
                self.session.add(models.StrategyTrialRow(fingerprint=found))
                known.add(found)
        self.session.commit()

    def count(self) -> int:
        builtin = {spec.fingerprint(strategy) for strategy in catalog.BUILTIN}
        return len(self.fingerprints() | builtin)


WeightsOf = Callable[[spec.InvestmentStrategy], Mapping[str, float] | None]


class IncubationStore:
    """The day each strategy's current rules were saved (custom ones) or first seen by the
    app (predefined ones)."""

    def __init__(self, session: sqlmodel.Session) -> None:
        self.session = session

    def row(self, key: str) -> models.StrategyIncubationRow | None:
        query = sqlmodel.select(models.StrategyIncubationRow).where(
            models.StrategyIncubationRow.key == key
        )
        return self.session.exec(query).first()

    def started(self) -> dict[str, pendulum.Date]:
        rows = self.session.exec(sqlmodel.select(models.StrategyIncubationRow)).all()
        return {row.key: market.as_date(row.started_on) for row in rows}

    def weights(self) -> dict[str, dict[str, float]]:
        """Starting weights stored with the live track, by strategy key."""
        rows = self.session.exec(sqlmodel.select(models.StrategyIncubationRow)).all()
        return {row.key: dict(row.weights) for row in rows if row.weights}

    def sync(
        self,
        strategy: spec.InvestmentStrategy,
        today: pendulum.Date,
        weights: Mapping[str, float] | None = None,
    ) -> pendulum.Date:
        """Start (or restart, when a rule changed) the live track today.

        ``weights`` (a holdings strategy's starting weights today) are kept with the start;
        an unchanged strategy keeps the weights of its start day.
        """
        found = spec.fingerprint(strategy)
        row = self.row(strategy.key)
        if row is not None and row.fingerprint == found:
            return market.as_date(row.started_on)
        row = row or models.StrategyIncubationRow(
            key=strategy.key, fingerprint=found, started_on=today
        )
        row.fingerprint = found
        row.started_on = today
        row.weights = dict(weights) if weights else None
        self.session.add(row)
        self.session.commit()
        return today

    def track_builtin(self, today: pendulum.Date, weights_of: WeightsOf) -> None:
        """Start the live track of each predefined strategy the first time the app sees it,
        or sees its rules changed by an update. ``weights_of`` gives a holdings strategy's
        starting weights."""
        for strategy in catalog.BUILTIN:
            row = self.row(strategy.key)
            if row is not None and row.fingerprint == spec.fingerprint(strategy):
                continue
            weights = weights_of(strategy) if strategy.universe is spec.Universe.holdings else None
            self.sync(strategy, today, weights)

    def delete(self, key: str) -> None:
        row = self.row(key)
        if row is not None:
            self.session.delete(row)
            self.session.commit()
