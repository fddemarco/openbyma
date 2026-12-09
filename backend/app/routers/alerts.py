"""Alert rules, the alerts they fired, and the checks (in the app, and by email)."""

import logging

import fastapi
import pendulum
import pydantic
import sqlmodel

from app import alerts, db, instruments, market, models, strategies, summary, warehouse
from app.config import get_settings
from app.routers import summary as summary_router

router = fastapi.APIRouter(prefix="/alerts", tags=["alerts"])
log = logging.getLogger(__name__)


class StrategyChoice(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str
    name: str


class AlertOptions(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    conditions: list[alerts.ConditionInfo]
    presets: list[alerts.Preset]
    strategies: list[StrategyChoice] = pydantic.Field(description="Saved strategies (incubated)")
    signals_available: bool
    mail_configured: bool


class AlertCheckResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    fired: list[models.AlertEventRead]
    emailed: int = pydantic.Field(description="Alerts sent by email now")
    rules: int = pydantic.Field(description="Enabled rules checked")


def get_today() -> pendulum.Date:
    """Today in New York (strategy live tracks use Yahoo prices); tests override it."""
    return market.NYSE.today()


def find(session: sqlmodel.Session, rule_id: int) -> models.AlertRule:
    row = alerts.AlertStore(session).rule(rule_id)
    if row is None:
        raise fastapi.HTTPException(404, f"No alert {rule_id}")
    return row


def validate(body: models.AlertRuleCreate) -> None:
    info = alerts.INFO[body.condition]
    if info.scope == "strategy" and not body.strategy_key:
        raise fastapi.HTTPException(422, "Pick the strategy to watch")
    if info.unit == "price" and (body.value is None or not body.symbol):
        raise fastapi.HTTPException(422, "A price alert needs an instrument and a price")
    if body.value is not None and body.value < 0:
        raise fastapi.HTTPException(422, "The value can't be negative")


@router.get("/options")
def options(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    mailer: summary.Mailer | None = fastapi.Depends(summary_router.get_mailer),
) -> AlertOptions:
    return AlertOptions(
        conditions=alerts.CONDITIONS,
        presets=alerts.PRESETS,
        strategies=[
            StrategyChoice(key=strategy.key, name=strategy.name)
            for strategy in strategies.StrategyStore(session).all()
            if not strategy.builtin
        ],
        signals_available=instruments.Quotes(store).has_signals(),
        mail_configured=mailer is not None,
    )


@router.get("/rules")
def list_rules(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.AlertRuleRead]:
    return alerts.AlertStore(session).rules()


@router.post("/rules", status_code=201)
def create_rule(
    body: models.AlertRuleCreate, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> models.AlertRuleRead:
    validate(body)
    return alerts.AlertStore(session).add(body)


@router.put("/rules/{rule_id}")
def update_rule(
    rule_id: int,
    body: models.AlertRuleCreate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> models.AlertRuleRead:
    validate(body)
    return alerts.AlertStore(session).update(find(session, rule_id), body)


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)) -> None:
    alerts.AlertStore(session).delete(find(session, rule_id))


@router.get("/events")
def list_events(
    limit: int = fastapi.Query(100, ge=1, le=1000),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.AlertEventRead]:
    """Alerts that fired, newest first."""
    return alerts.AlertStore(session).events(limit=limit)


@router.get("/unseen")
def unseen(session: sqlmodel.Session = fastapi.Depends(db.get_session)) -> int:
    """How many fired alerts are not marked seen (the nav badge)."""
    return alerts.AlertStore(session).unseen()


@router.post("/events/seen", status_code=204)
def mark_seen(
    event_ids: list[int] | None = fastapi.Body(None),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> None:
    """Mark these alerts seen, or all of them without a body."""
    alerts.AlertStore(session).mark_seen(event_ids)


@router.post("/check")
def check(
    email: bool = False,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
    mailer: summary.Mailer | None = fastapi.Depends(summary_router.get_mailer),
) -> AlertCheckResult:
    """Check every enabled rule against the loaded data now; with ``email``, also send the
    alerts that fired (when Gmail is configured)."""
    rules = alerts.AlertStore(session).rules()
    fired = alerts.run_checks(session, store, today)
    emailed = 0
    if email and mailer is not None and fired:
        emailed = alerts.send(
            fired, rules, mailer, summary_router.recipients(), get_settings().app_url
        )
        log.info("Emailed %d alerts", emailed)
    enabled = sum(1 for rule in rules if rule.enabled)
    return AlertCheckResult(fired=fired, emailed=emailed, rules=enabled)
