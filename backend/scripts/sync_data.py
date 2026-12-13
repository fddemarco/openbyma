"""Move the warehouse to and from the private Hugging Face dataset (HF_DATASET, HF_TOKEN).

Stop ``make dev-admin-api`` first, or use the admin app's Data sync buttons instead.

    uv run python -m scripts.sync_data pull    # replace local tables with the snapshot
    uv run python -m scripts.sync_data push    # publish local tables as the snapshot
"""

import logging

import typer

from app import storage
from app.logs import configure_logging

cli = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)


def snapshot() -> storage.Snapshot:
    configure_logging()
    logging.getLogger().setLevel(logging.INFO)
    try:
        return storage.get_snapshot()
    except storage.StorageNotConfiguredError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None


@cli.command()
def pull() -> None:
    """Replace the local warehouse tables with the published snapshot."""
    report = snapshot().restore()
    typer.echo(f"Restored {len(report.tables)} table(s)")


@cli.command()
def push(message: str = typer.Option("Weekly update", help="Commit message.")) -> None:
    """Publish every local warehouse table as the snapshot."""
    report = snapshot().publish(message)
    typer.echo(f"Published {len(report.tables)} table(s)")


if __name__ == "__main__":
    cli()
