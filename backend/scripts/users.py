"""Each user's alerts and weekly summary, from the command line (the weekly job runs these
after the loads). Data loads are in ``scripts.load_byma``.

    uv run python -m scripts.users alerts --send
    uv run python -m scripts.users summary --send
    uv run python -m scripts.users summary --user you@example.com --out summary.html
    uv run python -m scripts.users claim you@example.com
"""

import logging
import pathlib
from typing import Annotated

import sqlmodel
import typer

from app import (
    alerts,
    config,
    db,
    holdings,
    logs,
    market,
    models,
    strategies,
    summary,
    users,
    warehouse,
)

cli = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)
log = logging.getLogger(__name__)

Verbose = Annotated[bool, typer.Option("--verbose", "-v", help="Log at DEBUG.")]
UserOption = Annotated[
    str | None, typer.Option("--user", help="Only this user (sign-in address); default: all.")
]


@cli.callback()
def main() -> None:
    pass


def setup_logging(verbose: bool) -> None:
    logs.configure_logging("DEBUG" if verbose else None)
    logging.getLogger().setLevel(logging.INFO)


def mailer_from(settings: config.Settings) -> summary.Mailer | None:
    if settings.gmail_user and settings.gmail_app_password:
        return summary.GmailMailer(settings.gmail_user, settings.gmail_app_password)
    return None


def outbox_from(settings: config.Settings) -> alerts.Channels:
    """Email (GMAIL_USER, GMAIL_APP_PASSWORD) and Telegram (TELEGRAM_BOT_TOKEN), to where
    each user asked in Settings."""
    return alerts.Channels(mailer_from(settings), settings.telegram_bot_token, settings.app_url)


def chosen(session: sqlmodel.Session, email: str | None) -> list[models.User]:
    store = users.UserStore(session)
    if email is None:
        return store.all()
    found = store.by_email(email)
    if found is None:
        raise typer.BadParameter(f"No user {email}")
    return [found]


@cli.command("alerts")
def check_alerts(
    send: Annotated[
        bool, typer.Option(help="Send what fires to where each user asked (email, Telegram).")
    ] = False,
    verbose: Verbose = False,
) -> None:
    """Check every user's alert rules against the loaded data."""
    setup_logging(verbose)
    db.init_db()
    settings = config.get_settings()
    with sqlmodel.Session(db.get_engine()) as session:
        results = alerts.check_everyone(
            session,
            warehouse.get_warehouse(),
            market.NYSE.today(),
            outbox_from(settings) if send else None,
        )
    for result in results:
        sent = f", sent {result.sent} by {', '.join(result.channels)}" if result.sent else ""
        typer.echo(f"user {result.user_id}: {result.fired} alerts fired{sent}")
    typer.echo(f"checked {len(results)} users with enabled rules")


def build_summary(
    session: sqlmodel.Session, user_id: int, settings: config.Settings
) -> summary.Rendered:
    data = warehouse.get_warehouse()
    today = market.NYSE.today()
    alerts.StrategyChecker(session, data, today, user_id).track_builtin()
    incubations = strategies.IncubationStore(session, user_id)
    filled = summary.SummaryBuilder(
        data,
        list(session.exec(sqlmodel.select(models.CedearMapping)).all()),
        today,
        holdings.load_book(session, user_id),
        strategies.StrategyStore(session, user_id).all(),
        settings.app_url,
        incubations.started(),
        alerts.for_email(session, user_id),
        incubations.weights(),
    )
    return summary.render(filled.build(summary.TemplateStore(session, user_id).load()))


@cli.command("summary")
def weekly_summary(
    send: Annotated[
        bool, typer.Option(help="Email it (GMAIL_USER, GMAIL_APP_PASSWORD) to each user.")
    ] = False,
    email: UserOption = None,
    out: Annotated[
        pathlib.Path | None, typer.Option(help="Also write the HTML here (one user only).")
    ] = None,
    verbose: Verbose = False,
) -> None:
    """Fill each user's saved summary template and print or send it. With --send, only users
    who kept the weekly summary on in Settings get it; their alerts are checked first."""
    setup_logging(verbose)
    db.init_db()
    settings = config.get_settings()
    mailer = mailer_from(settings)
    if send and mailer is None:
        typer.echo("GMAIL_USER and GMAIL_APP_PASSWORD are not set: not sent", err=True)
        raise typer.Exit(1)
    failed = 0
    with sqlmodel.Session(db.get_engine()) as session:
        people = chosen(session, email)
        if out is not None and len(people) != 1:
            raise typer.BadParameter("--out needs --user")
        for user in people:
            user_id = models.require_id(user)
            if send and not user.weekly_summary:
                continue
            try:
                if send:
                    alerts.run_checks(
                        session, warehouse.get_warehouse(), market.NYSE.today(), user_id
                    )
                rendered = build_summary(session, user_id, settings)
                if out is not None:
                    out.write_text(rendered.html)
                if mailer is not None and send:
                    mailer.send(
                        rendered.subject, rendered.html, rendered.text, users.recipients(user)
                    )
                    typer.echo(f"user {user_id}: sent ({rendered.words} words)")
                else:
                    typer.echo(rendered.text)
            except Exception:
                session.rollback()
                log.exception("Summary for user %d failed", user_id)
                failed += 1
    if failed:
        raise typer.Exit(1)


@cli.command("claim")
def claim(
    email: Annotated[str, typer.Argument(help="The Google account that gets the rows.")],
    verbose: Verbose = False,
) -> None:
    """Give the holdings, trades, alerts and strategies saved before the app had users to one
    account, once. Run it against the shared database (DATABASE_URL); later runs find nothing."""
    setup_logging(verbose)
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        moved = users.claim_legacy_rows(session, email.strip().lower())
    typer.echo(f"gave {moved} rows to {email.strip().lower()}")


if __name__ == "__main__":
    cli()
