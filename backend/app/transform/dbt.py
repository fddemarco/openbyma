"""Runs ``dbt build`` in-process, one build at a time."""

import threading

import pydantic
from dbt.artifacts.schemas import run as dbt_run
from dbt.cli import main as dbt_cli

from app import config

TRANSFORM_DIR = config.PROJECT_DIR / "transform"
running = threading.Lock()


class AlreadyRunning(RuntimeError):
    pass


class TransformResult(pydantic.BaseModel):
    success: bool
    results: list[dict[str, str]]
    error: str | None = None


def build(select: str | None = None) -> TransformResult:
    """``dbt build`` (optionally ``--select``); raises ``AlreadyRunning`` during another."""
    if not running.acquire(blocking=False):
        raise AlreadyRunning("A dbt run is already in progress")
    try:
        args = [
            "build",
            "--project-dir",
            str(TRANSFORM_DIR),
            "--profiles-dir",
            str(TRANSFORM_DIR),
            "--vars",
            f"{{duckdb_path: '{config.get_settings().duckdb_path()}'}}",
        ]
        if select:
            args += ["--select", select]
        result = dbt_cli.dbtRunner().invoke(args)
        # The result type depends on the dbt command; `build` returns a RunExecutionResult.
        results = (
            [
                {"node": node.node.unique_id, "status": str(node.status)}
                for node in result.result.results
            ]
            if isinstance(result.result, dbt_run.RunExecutionResult)
            else []
        )
        error = str(result.exception) if result.exception else None
        return TransformResult(success=result.success, results=results, error=error)
    finally:
        running.release()
