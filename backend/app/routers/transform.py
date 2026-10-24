"""Runs the dbt project in ../transform against the shared DuckDB warehouse."""

import threading

from dbt.artifacts.schemas.run import RunExecutionResult
from dbt.cli.main import dbtRunner
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import PROJECT_DIR, get_settings

router = APIRouter(prefix="/transform", tags=["transform"])

TRANSFORM_DIR = PROJECT_DIR / "transform"
_running = threading.Lock()


class TransformResult(BaseModel):
    success: bool
    results: list[dict[str, str]]
    error: str | None = None


@router.post("/run")
def run_transform(select: str | None = None) -> TransformResult:
    if not _running.acquire(blocking=False):
        raise HTTPException(409, "A dbt run is already in progress")
    try:
        args = [
            "build",
            "--project-dir",
            str(TRANSFORM_DIR),
            "--profiles-dir",
            str(TRANSFORM_DIR),
            "--vars",
            f"{{duckdb_path: '{get_settings().duckdb_path()}'}}",
        ]
        if select:
            args += ["--select", select]
        result = dbtRunner().invoke(args)
        # The result type depends on the dbt command; `build` returns a RunExecutionResult.
        results = (
            [{"node": r.node.unique_id, "status": str(r.status)} for r in result.result.results]
            if isinstance(result.result, RunExecutionResult)
            else []
        )
        error = str(result.exception) if result.exception else None
        return TransformResult(success=result.success, results=results, error=error)
    finally:
        _running.release()
