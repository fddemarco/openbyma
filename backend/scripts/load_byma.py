"""Load BYMA and Yahoo data and build indicators from the command line through the pipeline runner.

Creates or updates the ``byma-candles`` / ``yahoo-market`` / ``indicators`` pipeline rows, so
CLI runs show up in the UI's run history. Stop ``make dev-api`` first: DuckDB allows one
writer process per file.

    uv run python -m scripts.load_byma candles --symbols GGAL,YPFD --resolution D
    uv run python -m scripts.load_byma yahoo --top 500 --budget-minutes 30
    uv run python -m scripts.load_byma cedears-sync
    uv run python -m scripts.load_byma indicators
"""

import logging
from typing import Annotated, Any

import typer
from pydantic import BaseModel
from sqlmodel import Session, select

from app import cedears, warehouse
from app.db import get_engine, init_db
from app.etl import create_run, execute_run
from app.logs import configure_logging
from app.models import Pipeline, Run, RunStatus, require_id

cli = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)


@cli.callback()
def main() -> None:
    # A callback keeps `candles` a subcommand: Typer flattens single-command apps.
    pass


class CandleParams(BaseModel):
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
Indices = Annotated[
    str | None, typer.Option(help="Comma separated index symbols, e.g. M (S&P Merval).")
]


def setup_logging(verbose: bool) -> None:
    configure_logging("DEBUG" if verbose else None)
    logging.getLogger().setLevel(logging.INFO)


def load(source: str, params: dict[str, Any], dataset: str, full_refresh: bool) -> None:
    """Upsert the pipeline row for ``source``, run it, and report the outcome."""
    init_db()
    name = source.replace("_", "-")
    with Session(get_engine()) as session:
        pipeline = session.exec(select(Pipeline).where(Pipeline.name == name)).first()
        if pipeline is None:
            pipeline = Pipeline(name=name, source=source, dataset=dataset)
        pipeline.params = {**(pipeline.params or {}), **params}
        pipeline.dataset = dataset
        session.add(pipeline)
        session.commit()
        session.refresh(pipeline)
        typer.echo(f"Pipeline {pipeline.name!r} (id {pipeline.id}) params={pipeline.params}")
        run_id = require_id(create_run(session, pipeline))

    execute_run(run_id, refresh="drop_sources" if full_refresh else None)

    with Session(get_engine()) as session:
        run = session.get(Run, run_id)
    if run is None:
        typer.echo(f"Run {run_id} disappeared", err=True)
        raise typer.Exit(1)
    typer.echo(f"Run {run.id}: {run.status} rows_loaded={run.rows_loaded}")
    for warning in run.warnings:
        typer.echo(f"  warning: {warning}")
    if run.status == RunStatus.partial:
        typer.echo("Partial run: some data was not loaded (see the warnings); run it again.")
    elif run.status != RunStatus.success:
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
    load("byma_candles", params.model_dump(exclude_none=True), dataset, full_refresh)


class YahooParams(BaseModel):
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
    load("yahoo_market", params.model_dump(exclude_none=True), dataset, full_refresh)


@cli.command("cedears-sync")
def cedears_sync(verbose: Verbose = False) -> None:
    """Map every listed CEDEAR to its US ticker and infer ratios (manual edits are kept)."""
    setup_logging(verbose)
    init_db()
    with Session(get_engine()) as session:
        report = cedears.CedearMapper(warehouse.get_warehouse(), session).sync()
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


if __name__ == "__main__":
    cli()
