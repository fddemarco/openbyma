"""The run job (Cloud Run job ``openbyma-run``): one load the admin app started, in its own
container. Restores the warehouse from the snapshot, runs, then publishes the snapshot again.
Google stops the execution at the job's task timeout (``RUN_TIMEOUT_MINUTES``); the admin app
then marks the run failed.

    python -m scripts.run_job run 42     # pipeline run 42 (created by the admin app)
    python -m scripts.run_job chain      # the daily chain: candles, dbt build, indicators
"""

import logging

import sqlmodel
import typer

from app import db, etl, logs, models, schedule, storage

cli = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)
log = logging.getLogger(__name__)

LOADED = (models.RunStatus.success, models.RunStatus.partial)


def setup() -> storage.Snapshot:
    logs.configure_logging()
    logging.getLogger().setLevel(logging.INFO)
    db.init_db()
    return storage.get_snapshot()


def new_session() -> sqlmodel.Session:
    return sqlmodel.Session(db.get_engine())


def fail_run(run_id: int, error: str) -> None:
    with new_session() as session:
        run = session.get(models.Run, run_id)
        if run is not None:
            run.status = models.RunStatus.failed
            run.error = error
            run.finished_at = models.utcnow()
            session.commit()


@cli.command()
def run(run_id: int) -> None:
    """Run one pipeline run, then publish what it loaded."""
    snapshot = setup()
    try:
        snapshot.restore()
    except Exception as error:
        log.exception("Run %s: could not restore the snapshot", run_id)
        fail_run(run_id, f"Could not restore the snapshot before the run: {error}")
        raise typer.Exit(1) from None
    etl.execute_run(run_id)
    with new_session() as session:
        finished = session.get(models.Run, run_id)
        status = finished.status if finished is not None else None
    if status not in LOADED:
        typer.echo(f"Run {run_id}: {status}; nothing published", err=True)
        raise typer.Exit(1)
    snapshot.publish(f"Run {run_id}")
    typer.echo(f"Run {run_id}: {status}, published")


@cli.command()
def chain() -> None:
    """Run the daily chain (any day), then publish whatever loaded."""
    snapshot = setup()
    snapshot.restore()
    result = schedule.DailyChain(new_session).run()
    for step in result.steps:
        typer.echo(f"{step.name}: {step.status} {step.detail}".rstrip())
    if any(step.status in ("success", "partial") for step in result.steps):
        snapshot.publish(f"Daily chain {result.market_date}")
    if not result.success:
        raise typer.Exit(1)


if __name__ == "__main__":
    cli()
