"""The weekly summary: edit the template, preview it, send it."""

import logging

import fastapi
import pendulum
import pydantic
import sqlmodel

from app import alerts, config, db, holdings, market, models, strategies, summary, warehouse

router = fastapi.APIRouter(prefix="/summary", tags=["summary"])
log = logging.getLogger(__name__)


class ErrorDetail(pydantic.BaseModel):
    detail: str


class SummaryOptions(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    metrics: dict[str, str] = pydantic.Field(description="Fundamentals a check can use")
    mail_configured: bool
    recipients: list[str]


class Preview(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    summary: summary.Summary
    rendered: summary.Rendered


class SendResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    subject: str
    recipients: list[str]
    minutes: float


def get_today() -> pendulum.Date:
    """Today in New York (US earnings dates); tests override it."""
    return market.NYSE.today()


def get_mailer() -> summary.Mailer | None:
    """Gmail from GMAIL_USER / GMAIL_APP_PASSWORD; None when unset. Tests override it."""
    settings = config.get_settings()
    if not (settings.gmail_user and settings.gmail_app_password):
        return None
    return summary.GmailMailer(settings.gmail_user, settings.gmail_app_password)


def recipients() -> list[str]:
    settings = config.get_settings()
    return summary.recipients_from(settings.gmail_user, settings.summary_recipients)


def build(
    spec: summary.Template,
    session: sqlmodel.Session,
    store: warehouse.Warehouse,
    today: pendulum.Date,
) -> Preview:
    mapping = list(session.exec(sqlmodel.select(models.CedearMapping)).all())
    book = holdings.load_book(session)
    playbook = strategies.StrategyStore(session).all()
    alerts.StrategyChecker(session, store, today).track_builtin()
    incubations = strategies.IncubationStore(session).started()
    builder = summary.SummaryBuilder(
        store,
        mapping,
        today,
        book,
        playbook,
        config.get_settings().app_url,
        incubations,
        alerts.for_email(session),
        strategies.IncubationStore(session).weights(),
    )
    filled = builder.build(spec)
    return Preview(summary=filled, rendered=summary.render(filled))


@router.get("/template")
def get_template(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> summary.Template:
    return summary.TemplateStore(session).load()


@router.put("/template")
def save_template(
    spec: summary.Template,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> summary.Template:
    return summary.TemplateStore(session).save(spec)


@router.delete("/template")
def reset_template(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> summary.Template:
    """Forget the saved template and return the defaults."""
    return summary.TemplateStore(session).reset()


@router.get("/options")
def options(mailer: summary.Mailer | None = fastapi.Depends(get_mailer)) -> SummaryOptions:
    return SummaryOptions(
        metrics=summary.METRICS,
        mail_configured=mailer is not None,
        recipients=recipients(),
    )


@router.post("/preview")
def preview(
    spec: summary.Template,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> Preview:
    """Fill ``spec`` (saved or not) with the current data."""
    return build(spec, session, store, today)


@router.post(
    "/send",
    responses={409: {"model": ErrorDetail, "description": "Gmail is not configured"}},
)
def send(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
    mailer: summary.Mailer | None = fastapi.Depends(get_mailer),
) -> SendResult:
    """Send the saved template's summary now."""
    addresses = recipients()
    if mailer is None or not addresses:
        raise fastapi.HTTPException(409, "Set GMAIL_USER and GMAIL_APP_PASSWORD in .env")
    alerts.run_checks(session, store, today)
    built = build(summary.TemplateStore(session).load(), session, store, today)
    mailer.send(built.rendered.subject, built.rendered.html, built.rendered.text, addresses)
    log.info("Sent the weekly summary to %s", ", ".join(addresses))
    return SendResult(
        subject=built.rendered.subject, recipients=addresses, minutes=built.rendered.minutes
    )
