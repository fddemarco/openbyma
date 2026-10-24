"""Load BYMA data from the command line through the app's pipeline runner.

Creates or updates the ``byma-candles`` / ``byma-snapshots`` pipeline rows, so
CLI runs show up in the UI's run history. Stop ``make dev-api`` first: DuckDB
allows one writer process per file.

    uv run python -m scripts.load_byma candles --symbols GGAL,YPFD --resolution D
    uv run python -m scripts.load_byma snapshots --symbols GGAL,YPFD
"""

import logging
from typing import Annotated, Any

import typer
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import get_engine, init_db
from app.etl import create_run, execute_run
from app.logs import configure_logging
from app.models import Pipeline, Run, RunStatus, require_id

cli = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)


class SnapshotParams(BaseModel):
    """Source arguments set from the CLI; unset ones keep the pipeline's saved value."""

    symbols: list[str] | None = None
    settlement: str | None = None
    panels: list[str] | None = None


class CandleParams(SnapshotParams):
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
    if run.status != RunStatus.success:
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


@cli.command()
def snapshots(
    symbols: Symbols = None,
    panels: Panels = None,
    settlement: SettlementOption = None,
    dataset: Dataset = "byma",
    full_refresh: FullRefresh = False,
    verbose: Verbose = False,
) -> None:
    """Quotes for --symbols and full panel snapshots (append)."""
    setup_logging(verbose)
    params = SnapshotParams(
        symbols=comma_separated(symbols), panels=comma_separated(panels), settlement=settlement
    )
    load("byma_snapshots", params.model_dump(exclude_none=True), dataset, full_refresh)


if __name__ == "__main__":
    cli()
