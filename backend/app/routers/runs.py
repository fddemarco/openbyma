import fastapi
import sqlmodel

from app import db, models

router = fastapi.APIRouter(prefix="/runs", tags=["runs"])


@router.get("")
def list_runs(
    pipeline_id: int | None = None,
    limit: int = 50,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.RunRead]:
    query = sqlmodel.select(models.Run).order_by(sqlmodel.col(models.Run.id).desc()).limit(limit)
    if pipeline_id is not None:
        query = query.where(models.Run.pipeline_id == pipeline_id)
    return [models.RunRead.model_validate(run) for run in session.exec(query).all()]


@router.get("/{run_id}")
def get_run(
    run_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> models.RunRead:
    run = session.get(models.Run, run_id)
    if run is None:
        raise fastapi.HTTPException(404, "Run not found")
    return models.RunRead.model_validate(run)
