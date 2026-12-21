import logging

import fastapi
import sqlmodel
from sqlalchemy import exc as sqlalchemy_errors

from app import db, etl, models, storage
from app.admin_api import launch

router = fastapi.APIRouter(prefix="/pipelines", tags=["pipelines"])
log = logging.getLogger(__name__)


def get_or_404(session: sqlmodel.Session, pipeline_id: int) -> models.Pipeline:
    pipeline = session.get(models.Pipeline, pipeline_id)
    if pipeline is None:
        raise fastapi.HTTPException(404, "Pipeline not found")
    return pipeline


def validate_source(source: str) -> None:
    if source not in etl.SOURCES:
        raise fastapi.HTTPException(
            422, f"Unknown source {source!r}. Available: {sorted(etl.SOURCES)}"
        )


def commit(session: sqlmodel.Session) -> None:
    try:
        session.commit()
    except sqlalchemy_errors.IntegrityError:
        session.rollback()
        raise fastapi.HTTPException(409, "A pipeline with that name already exists") from None


@router.get("/sources")
def list_sources() -> list[str]:
    return sorted(etl.SOURCES)


@router.get("")
def list_pipelines(
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> list[models.PipelineRead]:
    query = sqlmodel.select(models.Pipeline).order_by(sqlmodel.col(models.Pipeline.name))
    return [models.PipelineRead.model_validate(pipeline) for pipeline in session.exec(query).all()]


@router.post("", status_code=201)
def create_pipeline(
    body: models.PipelineCreate, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> models.PipelineRead:
    validate_source(body.source)
    pipeline = models.Pipeline.model_validate(body)
    session.add(pipeline)
    commit(session)
    session.refresh(pipeline)
    log.info("Created pipeline %s %r (source %s)", pipeline.id, pipeline.name, pipeline.source)
    return models.PipelineRead.model_validate(pipeline)


@router.get("/{pipeline_id}")
def get_pipeline(
    pipeline_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> models.PipelineRead:
    return models.PipelineRead.model_validate(get_or_404(session, pipeline_id))


@router.patch("/{pipeline_id}")
def update_pipeline(
    pipeline_id: int,
    body: models.PipelineUpdate,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
) -> models.PipelineRead:
    pipeline = get_or_404(session, pipeline_id)
    changes = body.model_dump(exclude_unset=True)
    if "source" in changes:
        validate_source(changes["source"])
    pipeline.sqlmodel_update(changes)
    commit(session)
    session.refresh(pipeline)
    log.info("Updated pipeline %s %r: %s", pipeline.id, pipeline.name, sorted(changes))
    return models.PipelineRead.model_validate(pipeline)


@router.delete("/{pipeline_id}", status_code=204)
def delete_pipeline(
    pipeline_id: int, session: sqlmodel.Session = fastapi.Depends(db.get_session)
) -> None:
    pipeline = get_or_404(session, pipeline_id)
    runs = sqlmodel.select(models.Run).where(models.Run.pipeline_id == pipeline_id)
    for run in session.exec(runs):
        session.delete(run)
    session.delete(pipeline)
    session.commit()
    log.info("Deleted pipeline %s %r and its runs", pipeline_id, pipeline.name)


@router.post("/{pipeline_id}/run", status_code=202)
def run_pipeline(
    pipeline_id: int,
    background: fastapi.BackgroundTasks,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    job: storage.RunJob | None = fastapi.Depends(launch.get_run_job),
) -> models.RunRead:
    """Start a run: 409 while another run (or job execution) hasn't finished."""
    pipeline = get_or_404(session, pipeline_id)
    if not pipeline.enabled:
        raise fastapi.HTTPException(409, "Pipeline is disabled")
    launch.ensure_idle(session, job)
    run = etl.create_run(session, pipeline)
    log.info("Queued run %s for pipeline %s %r", run.id, pipeline.id, pipeline.name)
    launch.start(session, run, job, background)
    return models.RunRead.model_validate(run)


@router.post("/{pipeline_id}/recover", status_code=202)
def recover_pipeline(
    pipeline_id: int,
    body: models.DateRange,
    background: fastapi.BackgroundTasks,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    job: storage.RunJob | None = fastapi.Depends(launch.get_run_job),
) -> models.RunRead:
    """Reload a range of market dates (inclusive; ``end`` defaults to today) without moving
    the incremental cursors. Rows are merged, so recovering loaded days is harmless."""
    pipeline = get_or_404(session, pipeline_id)
    if pipeline.source not in etl.RECOVERABLE:
        raise fastapi.HTTPException(422, f"Source {pipeline.source!r} has no recovery runs")
    if body.end is not None and body.end < body.start:
        raise fastapi.HTTPException(422, "end is before start")
    launch.ensure_idle(session, job)
    run = etl.create_run(session, pipeline, recover=body)
    log.info(
        "Queued recovery run %s for pipeline %r: %s..%s",
        run.id,
        pipeline.name,
        body.start,
        body.end,
    )
    launch.start(session, run, job, background)
    return models.RunRead.model_validate(run)
