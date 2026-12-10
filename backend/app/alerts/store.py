"""Alert rules and the alerts they fired, in the app database."""

import pendulum
import sqlmodel

from app import db, models
from app.alerts import catalog, evaluator


class AlertStore:
    def __init__(self, session: sqlmodel.Session, user_id: int) -> None:
        self.session = session
        self.user_id = user_id

    def rule_rows(self) -> list[models.AlertRule]:
        return list(
            self.session.exec(
                sqlmodel.select(models.AlertRule)
                .where(models.AlertRule.user_id == self.user_id)
                .order_by(sqlmodel.col(models.AlertRule.id))
            ).all()
        )

    def rules(self) -> list[models.AlertRuleRead]:
        return [models.AlertRuleRead.model_validate(row) for row in self.rule_rows()]

    def rule(self, rule_id: int) -> models.AlertRule | None:
        return db.owned(self.session, models.AlertRule, rule_id, self.user_id)

    def normalized(self, body: models.AlertRuleCreate) -> models.AlertRuleCreate:
        symbol = body.symbol.strip().upper() if body.symbol and body.symbol.strip() else None
        value = body.value
        if value is None:
            value = catalog.INFO[body.condition].default
        name = body.name.strip() or catalog.default_name(
            body.condition, value, symbol, body.strategy_key
        )
        return body.model_copy(update={"symbol": symbol, "value": value, "name": name})

    def add(self, body: models.AlertRuleCreate) -> models.AlertRuleRead:
        row = models.AlertRule.model_validate(self.normalized(body))
        row.user_id = self.user_id
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return models.AlertRuleRead.model_validate(row)

    def update(self, row: models.AlertRule, body: models.AlertRuleCreate) -> models.AlertRuleRead:
        changed = self.normalized(body)
        if (changed.condition, changed.symbol, changed.value, changed.strategy_key) != (
            row.condition,
            row.symbol,
            row.value,
            row.strategy_key,
        ):
            row.holding = []
        row.sqlmodel_update(changed.model_dump())
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return models.AlertRuleRead.model_validate(row)

    def delete(self, row: models.AlertRule) -> None:
        self.session.delete(row)
        self.session.commit()

    def events(
        self, limit: int = 100, since: pendulum.DateTime | None = None, unseen: bool = False
    ) -> list[models.AlertEventRead]:
        query = sqlmodel.select(models.AlertEvent).where(models.AlertEvent.user_id == self.user_id)
        if since is not None:
            query = query.where(sqlmodel.col(models.AlertEvent.created_at) >= since)
        if unseen:
            query = query.where(sqlmodel.col(models.AlertEvent.seen).is_(False))
        query = query.order_by(
            sqlmodel.col(models.AlertEvent.created_at).desc(),
            sqlmodel.col(models.AlertEvent.id).desc(),
        ).limit(limit)
        return [models.AlertEventRead.model_validate(row) for row in self.session.exec(query)]

    def unseen(self) -> int:
        return len(self.events(limit=1000, unseen=True))

    def mark_seen(self, event_ids: list[int] | None = None) -> None:
        query = sqlmodel.select(models.AlertEvent).where(
            models.AlertEvent.user_id == self.user_id,
            sqlmodel.col(models.AlertEvent.seen).is_(False),
        )
        if event_ids is not None:
            query = query.where(sqlmodel.col(models.AlertEvent.id).in_(event_ids))
        for row in self.session.exec(query):
            row.seen = True
            self.session.add(row)
        self.session.commit()

    def check(self, judge: evaluator.AlertEvaluator) -> list[models.AlertEventRead]:
        """Evaluate every enabled rule, store the alerts that fire, return them."""
        fired: list[models.AlertEvent] = []
        now = models.utcnow()
        for row in self.rule_rows():
            if not row.enabled:
                continue
            rule = models.AlertRuleRead.model_validate(row)
            holding, events = judge.evaluate(rule, row.holding)
            row.holding = holding
            row.checked_at = now
            self.session.add(row)
            for event in events:
                stored = models.AlertEvent(
                    user_id=self.user_id,
                    rule_id=rule.id,
                    rule_name=rule.name,
                    condition=rule.condition,
                    symbol=event.symbol,
                    market_date=event.market_date,
                    observed=event.observed,
                    message=event.message,
                    created_at=now,
                )
                self.session.add(stored)
                fired.append(stored)
        self.session.commit()
        for stored in fired:
            self.session.refresh(stored)
        return [models.AlertEventRead.model_validate(row) for row in fired]
