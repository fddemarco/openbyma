"""Load BYMA data from the command line through the app's pipeline runner.

Creates (or updates) the ``byma-candles`` / ``byma-snapshots`` pipeline rows,
so CLI runs show up in the UI's run history. Stop ``make dev-api`` first:
DuckDB allows one writer process per file.

    uv run python -m scripts.load_byma candles --symbols GGAL,YPFD --resolution D,5
    uv run python -m scripts.load_byma snapshots --symbols GGAL,YPFD
"""

import argparse
import logging
import sys
from typing import Any

from sqlmodel import Session, select

from app.db import get_engine, init_db
from app.etl.runner import create_run, execute_run
from app.logs import configure_logging
from app.models import Pipeline, Run, RunStatus

KINDS = {"candles": "byma_candles", "snapshots": "byma_snapshots"}


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("kind", choices=sorted(KINDS))
    p.add_argument(
        "--symbols", type=_csv, help='comma separated, e.g. GGAL,YPFD ("" = all in --panels)'
    )
    p.add_argument(
        "--panels",
        type=_csv,
        help="panels to use (leading-equity, general-equity, cedears, etf); for candles,\n"
        "the ticker universe when --symbols is empty",
    )
    p.add_argument("--settlement", help="CI, 24HS or 48HS (default 24HS)")
    p.add_argument("--resolution", type=_csv, help="candles: comma separated, e.g. D,5")
    p.add_argument("--since", help="candles: start date YYYY-MM-DD for the first load")
    p.add_argument("--backfill-days", type=int, help="candles: first load span (default 14)")
    p.add_argument("--indices", type=_csv, help="candles: index symbols, e.g. M")
    p.add_argument("--dataset", default="byma", help="DuckDB schema (default byma)")
    p.add_argument("--full-refresh", action="store_true", help="drop tables and state first")
    p.add_argument("-v", "--verbose", action="store_true", help="log every BYMA request")
    return p.parse_args(argv)


def build_params(args: argparse.Namespace) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if args.symbols is not None:
        params["symbols"] = args.symbols
    if args.settlement:
        params["settlement"] = args.settlement
    if args.panels:
        params["panels"] = args.panels
    if args.kind == "candles":
        if args.resolution:
            params["resolutions"] = args.resolution
        if args.since:
            params["start_date"] = args.since
        if args.backfill_days is not None:
            params["backfill_days"] = args.backfill_days
        if args.indices:
            params["include_indices"] = args.indices
    return params


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging("DEBUG" if args.verbose else None)
    logging.getLogger().setLevel(logging.INFO)  # CLI: show app INFO logs on the console
    init_db()
    name = f"byma-{args.kind}"
    with Session(get_engine()) as session:
        pipeline = session.exec(select(Pipeline).where(Pipeline.name == name)).first()
        if pipeline is None:
            pipeline = Pipeline(name=name, source=KINDS[args.kind], dataset=args.dataset)
        # CLI flags override what the row had; omitted flags keep previous params.
        pipeline.params = {**(pipeline.params or {}), **build_params(args)}
        pipeline.dataset = args.dataset
        session.add(pipeline)
        session.commit()
        session.refresh(pipeline)
        print(f"Pipeline {pipeline.name!r} (id {pipeline.id}) params={pipeline.params}")
        run_id = create_run(session, pipeline).id

    execute_run(run_id, refresh="drop_sources" if args.full_refresh else None)

    with Session(get_engine()) as session:
        run = session.get(Run, run_id)
        print(f"Run {run.id}: {run.status} rows_loaded={run.rows_loaded}")
        for warning in run.warnings:
            print(f"  warning: {warning}")
        if run.status != RunStatus.success:
            print(run.error, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
