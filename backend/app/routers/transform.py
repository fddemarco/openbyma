"""Runs the dbt project in ../transform against the shared DuckDB warehouse."""

import threading

import fastapi
import pydantic
from dbt.artifacts.schemas import run as dbt_run
from dbt.cli import main as dbt_cli

from app import config

router = fastapi.APIRouter(prefix="/transform", tags=["transform"])

TRANSFORM_DIR = config.PROJECT_DIR / "transform"
_running = threading.Lock()


class TransformResult(pydantic.BaseModel):
    success: bool
    results: list[dict[str, str]]
    error: str | None = None


@router.post("/run")
def run_transform(select: str | None = None) -> TransformResult:
    if not _running.acquire(blocking=False):
        raise fastapi.HTTPException(409, "A dbt run is already in progress")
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
        _running.release()
