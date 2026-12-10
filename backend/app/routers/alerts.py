"""Alert rules, the alerts they fired, and the checks (in the app, and by email)."""

import logging

import fastapi
import pendulum
import pydantic
import sqlmodel

from app import alerts, config, db, etl, instruments, market, models, strategies, summary, warehouse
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
    channels: list[str] = pydantic.Field(
        description="Where fired alerts can be sent (email, telegram), from the settings"
    )


class AlertCheckResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    fired: list[models.AlertEventRead]
    sent: int = pydantic.Field(description="Alerts sent now")
    channels: list[str] = pydantic.Field(description="The channels that took them")
    rules: int = pydantic.Field(description="Enabled rules checked")


def get_today() -> pendulum.Date:
    """Today in New York (strategy live tracks use Yahoo prices); tests override it."""
    return market.NYSE.today()


def get_notifiers(
    mailer: summary.Mailer | None = fastapi.Depends(summary_router.get_mailer),
) -> list[alerts.Notifier]:
    """Email and Telegram, as far as configured. Tests override it."""
    settings = config.get_settings()
    return alerts.configured(
        mailer,
        summary_router.recipients(),
        settings.telegram_bot_token,
        settings.telegram_chat_id,
        settings.app_url,
    )


def new_session() -> sqlmodel.Session:
    return sqlmodel.Session(db.get_engine())


def get_after_run(
    notifiers: list[alerts.Notifier] = fastapi.Depends(get_notifiers),
) -> etl.AfterRun:
    """The alert check run after each BYMA or indicators load."""
    return alerts.AfterLoadCheck(new_session, warehouse.get_warehouse, get_today, notifiers)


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
    if info.unit == "days" and body.value not in (None, *instruments.AVERAGE_DAYS):
        days = ", ".join(str(days) for days in instruments.AVERAGE_DAYS)
        raise fastapi.HTTPException(422, f"Pick an average of {days} days")


@router.get("/options")
def options(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    mailer: summary.Mailer | None = fastapi.Depends(summary_router.get_mailer),
    notifiers: list[alerts.Notifier] = fastapi.Depends(get_notifiers),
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
        channels=[notifier.channel() for notifier in notifiers],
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
    send: bool = False,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
    notifiers: list[alerts.Notifier] = fastapi.Depends(get_notifiers),
) -> AlertCheckResult:
    """Check every enabled rule against the loaded data now; with ``send``, also send the
    alerts that fired through the configured channels (email, Telegram)."""
    rules = alerts.AlertStore(session).rules()
    fired = alerts.run_checks(session, store, today)
    sent, delivered = alerts.send(fired, rules, notifiers) if send else (0, [])
    if sent:
        log.info("Sent %d alerts by %s", sent, ", ".join(delivered))
    enabled = sum(1 for rule in rules if rule.enabled)
    return AlertCheckResult(fired=fired, sent=sent, channels=delivered, rules=enabled)
