"""Runs the dbt project in ../transform against the shared DuckDB warehouse."""

import fastapi

from app import transform

router = fastapi.APIRouter(prefix="/transform", tags=["transform"])


@router.post("/run")
def run_transform(select: str | None = None) -> transform.TransformResult:
    try:
        return transform.build(select)
    except transform.AlreadyRunning as error:
        raise fastapi.HTTPException(409, str(error)) from error
