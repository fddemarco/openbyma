"""Load BYMA and Yahoo data and build indicators from the command line through the pipeline runner.

Creates or updates the ``byma-candles`` / ``yahoo-market`` / ``indicators`` pipeline rows, so
CLI runs show up in the UI's run history. Stop ``make dev-api`` first: DuckDB allows one
writer process per file.

    uv run python -m scripts.load_byma candles --symbols GGAL,YPFD --resolution D
    uv run python -m scripts.load_byma yahoo --top 500 --budget-minutes 30
    uv run python -m scripts.load_byma cedears-sync
    uv run python -m scripts.load_byma indicators
    uv run python -m scripts.load_byma alerts --send
    uv run python -m scripts.load_byma summary --send
"""

import datetime
import logging
import os
import pathlib
from typing import Annotated, Any

import pydantic
import sqlmodel
import typer

from app import (
    alerts,
    cedears,
    config,
    db,
    etl,
    holdings,
    logs,
    market,
    models,
    schedule,
    strategies,
    summary,
    warehouse,
)
from app.etl.sources import byma

cli = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)


@cli.callback()
def main() -> None:
    # A callback keeps `candles` a subcommand: Typer flattens single-command apps.
    pass


class CandleParams(pydantic.BaseModel):
    """Source arguments set from the CLI; unset ones keep the pipeline's saved value."""

    symbols: list[str] | None = None
    settlement: str | None = None
    panels: list[str] | None = None
    resolutions: list[str] | None = None
    start_date: str | None = None
    backfill_days: int | None = None
    include_indices: list[str] | None = None


def comma_separated(value: str | None) -> list[str] | None:
    """``"GGAL, YPFD"`` -> ``["GGAL", "YPFD"]``; ``""`` -> ``[]``; ``None`` stays unset."""
    if value is None:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]


Symbols = Annotated[
    str | None,
    typer.Option(help='Comma separated, e.g. GGAL,YPFD ("" = every ticker in --panels).'),
]
Panels = Annotated[
    str | None,
    typer.Option(help="Comma separated: leading-equity, general-equity, cedears, etf."),
]
SettlementOption = Annotated[str | None, typer.Option(help="CI, 24HS or 48HS (default 24HS).")]
Dataset = Annotated[str, typer.Option(help="DuckDB schema to load into.")]
FullRefresh = Annotated[bool, typer.Option(help="Drop the source's tables and state first.")]
Verbose = Annotated[bool, typer.Option("--verbose", "-v", help="Log every BYMA request.")]
Resolution = Annotated[str | None, typer.Option(help="Comma separated resolutions: D, W, M.")]
Since = Annotated[str | None, typer.Option(help="First-load start date, YYYY-MM-DD.")]
BackfillDays = Annotated[
    int | None, typer.Option(help="First-load span in days when --since is not set.")
]
RecoverFrom = Annotated[
    str | None,
    typer.Option(help="Recovery run: reload from this date (YYYY-MM-DD); cursors stay put."),
]
RecoverTo = Annotated[str | None, typer.Option(help="Last date of the recovery run (today).")]
Indices = Annotated[
    str | None, typer.Option(help="Comma separated index symbols, e.g. M (S&P Merval).")
]


def setup_logging(verbose: bool) -> None:
    logs.configure_logging("DEBUG" if verbose else None)
    logging.getLogger().setLevel(logging.INFO)


def current_trigger() -> models.RunTrigger:
    # Cloud Run sets CLOUD_RUN_JOB in its jobs: the weekly job there records runs like the
    # GitHub workflow it replaces.
    weekly = os.environ.get("GITHUB_ACTIONS") == "true" or bool(os.environ.get("CLOUD_RUN_JOB"))
    return models.RunTrigger.github if weekly else models.RunTrigger.cli


def recovery_range(start: str | None, end: str | None) -> models.DateRange | None:
    if start is None:
        if end is not None:
            raise typer.BadParameter("--recover-to needs --recover-from")
        return None
    return models.DateRange(
        start=datetime.date.fromisoformat(start),
        end=datetime.date.fromisoformat(end) if end else None,
    )


def configured_notifiers() -> list[alerts.Notifier]:
    """Email (GMAIL_USER, GMAIL_APP_PASSWORD), Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)."""
    settings = config.get_settings()
    mailer = (
        summary.GmailMailer(settings.gmail_user, settings.gmail_app_password)
        if settings.gmail_user and settings.gmail_app_password
        else None
    )
    return alerts.configured(
        mailer,
        summary.recipients_from(settings.gmail_user, settings.summary_recipients),
        settings.telegram_bot_token,
        settings.telegram_chat_id,
        settings.app_url,
    )


def new_session() -> sqlmodel.Session:
    return sqlmodel.Session(db.get_engine())


def load(
    source: str,
    params: dict[str, Any],
    dataset: str,
    full_refresh: bool,
    recover: models.DateRange | None = None,
) -> None:
    """Upsert the pipeline row for ``source``, run it, and report the outcome."""
    db.init_db()
    name = source.replace("_", "-")
    with sqlmodel.Session(db.get_engine()) as session:
        pipeline = session.exec(
            sqlmodel.select(models.Pipeline).where(models.Pipeline.name == name)
        ).first()
        if pipeline is None:
            pipeline = models.Pipeline(name=name, source=source, dataset=dataset)
        pipeline.params = {**(pipeline.params or {}), **params}
        pipeline.dataset = dataset
        session.add(pipeline)
        session.commit()
        session.refresh(pipeline)
        typer.echo(f"Pipeline {pipeline.name!r} (id {pipeline.id}) params={pipeline.params}")
        run_id = models.require_id(etl.create_run(session, pipeline, current_trigger(), recover))

    # BYMA and indicators loads are followed by the alert check (sent where configured).
    after = alerts.AfterLoadCheck(
        new_session, warehouse.get_warehouse, market.NYSE.today, configured_notifiers()
    )
    etl.execute_run(run_id, refresh="drop_sources" if full_refresh else None, after=after)

    with sqlmodel.Session(db.get_engine()) as session:
        run = session.get(models.Run, run_id)
    if run is None:
        typer.echo(f"Run {run_id} disappeared", err=True)
        raise typer.Exit(1)
    typer.echo(f"Run {run.id}: {run.status} rows_loaded={run.rows_loaded}")
    for warning in run.warnings:
        typer.echo(f"  warning: {warning}")
    if run.status == models.RunStatus.partial:
        typer.echo("Partial run: some data was not loaded (see the warnings); run it again.")
    elif run.status != models.RunStatus.success:
        typer.echo(run.error, err=True)
        raise typer.Exit(1)


@cli.command()
def candles(
    symbols: Symbols = None,
    panels: Panels = None,
    settlement: SettlementOption = None,
    resolution: Resolution = None,
    since: Since = None,
    backfill_days: BackfillDays = None,
    indices: Indices = None,
    dataset: Dataset = "byma",
    full_refresh: FullRefresh = False,
    recover_from: RecoverFrom = None,
    recover_to: RecoverTo = None,
    verbose: Verbose = False,
) -> None:
    """Daily OHLCV candles (incremental)."""
    setup_logging(verbose)
    params = CandleParams(
        symbols=comma_separated(symbols),
        panels=comma_separated(panels),
        settlement=settlement,
        resolutions=comma_separated(resolution),
        start_date=since,
        backfill_days=backfill_days,
        include_indices=comma_separated(indices),
    )
    load(
        "byma_candles",
        params.model_dump(exclude_none=True),
        dataset,
        full_refresh,
        recovery_range(recover_from, recover_to),
    )


class YahooParams(pydantic.BaseModel):
    """Yahoo source arguments set from the CLI; unset ones keep the pipeline's saved value."""

    top: int | None = None
    symbols: list[str] | None = None
    etfs: list[str] | None = None
    years: int | None = None
    budget_minutes: float | None = None


@cli.command()
def yahoo(
    top: Annotated[
        int | None, typer.Option(help="US stocks to keep, ranked by traded value (500).")
    ] = None,
    symbols: Annotated[str | None, typer.Option(help="Extra tickers, comma separated.")] = None,
    etfs: Annotated[str | None, typer.Option(help="ETF list, comma separated.")] = None,
    years: Annotated[int | None, typer.Option(help="First-load history in years (5).")] = None,
    budget_minutes: Annotated[
        float | None, typer.Option(help="Stop after this many minutes (30); resumes next run.")
    ] = None,
    dataset: Dataset = "yahoo",
    full_refresh: FullRefresh = False,
    recover_from: RecoverFrom = None,
    recover_to: RecoverTo = None,
    verbose: Verbose = False,
) -> None:
    """US daily candles, fundamentals and earnings from Yahoo Finance (incremental)."""
    setup_logging(verbose)
    params = YahooParams(
        top=top,
        symbols=comma_separated(symbols),
        etfs=comma_separated(etfs),
        years=years,
        budget_minutes=budget_minutes,
    )
    load(
        "yahoo_market",
        params.model_dump(exclude_none=True),
        dataset,
        full_refresh,
        recovery_range(recover_from, recover_to),
    )


@cli.command()
def seed() -> None:
    """Create the default pipelines (byma-candles, yahoo-market, indicators) that are missing."""
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        db.seed_pipelines(session)
        names = [pipeline.name for pipeline in session.exec(sqlmodel.select(models.Pipeline)).all()]
    typer.echo(f"Pipelines: {', '.join(sorted(names))}")


@cli.command("cedears-sync")
def cedears_sync(verbose: Verbose = False) -> None:
    """Map every listed CEDEAR to its US ticker and infer ratios (manual edits are kept)."""
    setup_logging(verbose)
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        lookup = byma.BymaClient().security_profile
        report = cedears.CedearMapper(warehouse.get_warehouse(), session, lookup).sync()
    typer.echo(
        f"added {len(report.added)}, updated {len(report.updated)}, "
        f"kept {len(report.kept_manual)} manual"
    )
    if report.not_on_yahoo:
        typer.echo(f"not in the Yahoo universe (check by hand): {', '.join(report.not_on_yahoo)}")


@cli.command()
def indicators(
    benchmark: Annotated[
        str, typer.Option(help="Index symbol for beta and relative strength.")
    ] = "M",
    dataset: Dataset = "analytics",
    verbose: Verbose = False,
) -> None:
    """Rebuild analytics.indicators from the dbt marts (run dbt first)."""
    setup_logging(verbose)
    load("indicators", {"benchmark": benchmark}, dataset, full_refresh=False)


@cli.command()
def daily(
    force: Annotated[bool, typer.Option(help="Run on a weekend or holiday too.")] = False,
    verbose: Verbose = False,
) -> None:
    """The daily chain after the close: BYMA candles, dbt build, then indicators and the alert
    check. For cron or Cloud Scheduler; the API runs it itself when DAILY_RUN_AT is set."""
    setup_logging(verbose)
    db.init_db()
    today = market.BYMA.today()
    if not force and not market.BYMA.is_trading_day(today):
        typer.echo(f"{today} is not a BYMA trading day: nothing to load (--force runs anyway).")
        return
    after = alerts.AfterLoadCheck(
        new_session, warehouse.get_warehouse, market.NYSE.today, configured_notifiers()
    )
    result = schedule.DailyChain(new_session, after=after).run()
    for step in result.steps:
        typer.echo(f"{step.name}: {step.status} {step.detail}".rstrip())
    if not result.success:
        raise typer.Exit(1)


@cli.command("alerts")
def check_alerts(
    send: Annotated[
        bool,
        typer.Option(
            help="Send the alerts that fire by email (GMAIL_USER, GMAIL_APP_PASSWORD) "
            "and Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)."
        ),
    ] = False,
    verbose: Verbose = False,
) -> None:
    """Check the alert rules (edited on the Alerts page) against the loaded data."""
    setup_logging(verbose)
    db.init_db()
    with sqlmodel.Session(db.get_engine()) as session:
        rules = alerts.AlertStore(session).rules()
        fired = alerts.run_checks(session, warehouse.get_warehouse(), market.NYSE.today())
    for event in fired:
        typer.echo(event.message)
    typer.echo(f"{len(fired)} alerts fired from {sum(rule.enabled for rule in rules)} rules")
    if send and fired:
        sent, delivered = alerts.send(fired, rules, configured_notifiers())
        typer.echo(f"sent {sent} alerts by {', '.join(delivered) or 'no channel'}")


@cli.command("summary")
def weekly_summary(
    send: Annotated[bool, typer.Option(help="Email it (GMAIL_USER, GMAIL_APP_PASSWORD).")] = False,
    out: Annotated[
        pathlib.Path | None, typer.Option(help="Also write the HTML to this file.")
    ] = None,
    verbose: Verbose = False,
) -> None:
    """Fill the saved summary template (edited on the Summary page) and print or send it."""
    setup_logging(verbose)
    db.init_db()
    settings = config.get_settings()
    with sqlmodel.Session(db.get_engine()) as session:
        if send:
            alerts.run_checks(session, warehouse.get_warehouse(), market.NYSE.today())
        spec = summary.TemplateStore(session).load()
        mapping = list(session.exec(sqlmodel.select(models.CedearMapping)).all())
        book = holdings.load_book(session)
        playbook = strategies.StrategyStore(session).all()
        alerts.StrategyChecker(
            session, warehouse.get_warehouse(), market.NYSE.today()
        ).track_builtin()
        incubations = strategies.IncubationStore(session).started()
        starting_weights = strategies.IncubationStore(session).weights()
        alert_events = alerts.for_email(session)
    filled = summary.SummaryBuilder(
        warehouse.get_warehouse(),
        mapping,
        market.NYSE.today(),
        book,
        playbook,
        settings.app_url,
        incubations,
        alert_events,
        starting_weights,
    )
    rendered = summary.render(filled.build(spec))
    if out:
        out.write_text(rendered.html)
    typer.echo(rendered.text)
    typer.echo(f"{rendered.words} words, about {rendered.minutes} minutes to read")
    if not send:
        return
    recipients = summary.recipients_from(settings.gmail_user, settings.summary_recipients)
    if not (settings.gmail_user and settings.gmail_app_password and recipients):
        typer.echo("GMAIL_USER and GMAIL_APP_PASSWORD are not set: not sent", err=True)
        raise typer.Exit(1)
    mailer = summary.GmailMailer(settings.gmail_user, settings.gmail_app_password)
    mailer.send(rendered.subject, rendered.html, rendered.text, recipients)
    typer.echo(f"sent to {', '.join(recipients)}")


if __name__ == "__main__":
    cli()
