import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db import get_session
from app.etl import RECOVERABLE, SOURCES, AfterRun, create_run, execute_run
from app.models import (
    DateRange,
    Pipeline,
    PipelineCreate,
    PipelineRead,
    PipelineUpdate,
    Run,
    RunRead,
    require_id,
)
from app.routers.alerts import get_after_run

router = APIRouter(prefix="/pipelines", tags=["pipelines"])
log = logging.getLogger(__name__)


def _get_or_404(session: Session, pipeline_id: int) -> Pipeline:
    pipeline = session.get(Pipeline, pipeline_id)
    if pipeline is None:
        raise HTTPException(404, "Pipeline not found")
    return pipeline


def _validate_source(source: str) -> None:
    if source not in SOURCES:
        raise HTTPException(422, f"Unknown source {source!r}. Available: {sorted(SOURCES)}")


def _commit(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "A pipeline with that name already exists") from None


@router.get("/sources")
def list_sources() -> list[str]:
    return sorted(SOURCES)


@router.get("")
def list_pipelines(session: Session = Depends(get_session)) -> list[PipelineRead]:
    pipelines = session.exec(select(Pipeline).order_by(Pipeline.name)).all()
    return [PipelineRead.model_validate(p) for p in pipelines]


@router.post("", status_code=201)
def create_pipeline(body: PipelineCreate, session: Session = Depends(get_session)) -> PipelineRead:
    _validate_source(body.source)
    pipeline = Pipeline.model_validate(body)
    session.add(pipeline)
    _commit(session)
    session.refresh(pipeline)
    log.info("Created pipeline %s %r (source %s)", pipeline.id, pipeline.name, pipeline.source)
    return PipelineRead.model_validate(pipeline)


@router.get("/{pipeline_id}")
def get_pipeline(pipeline_id: int, session: Session = Depends(get_session)) -> PipelineRead:
    return PipelineRead.model_validate(_get_or_404(session, pipeline_id))


@router.patch("/{pipeline_id}")
def update_pipeline(
    pipeline_id: int, body: PipelineUpdate, session: Session = Depends(get_session)
) -> PipelineRead:
    pipeline = _get_or_404(session, pipeline_id)
    changes = body.model_dump(exclude_unset=True)
    if "source" in changes:
        _validate_source(changes["source"])
    pipeline.sqlmodel_update(changes)
    _commit(session)
    session.refresh(pipeline)
    log.info("Updated pipeline %s %r: %s", pipeline.id, pipeline.name, sorted(changes))
    return PipelineRead.model_validate(pipeline)


@router.delete("/{pipeline_id}", status_code=204)
def delete_pipeline(pipeline_id: int, session: Session = Depends(get_session)) -> None:
    pipeline = _get_or_404(session, pipeline_id)
    for run in session.exec(select(Run).where(Run.pipeline_id == pipeline_id)):
        session.delete(run)
    session.delete(pipeline)
    session.commit()
    log.info("Deleted pipeline %s %r and its runs", pipeline_id, pipeline.name)


@router.post("/{pipeline_id}/run", status_code=202)
def run_pipeline(
    pipeline_id: int,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    after: AfterRun = Depends(get_after_run),
) -> RunRead:
    pipeline = _get_or_404(session, pipeline_id)
    if not pipeline.enabled:
        raise HTTPException(409, "Pipeline is disabled")
    run = create_run(session, pipeline)
    log.info("Queued run %s for pipeline %s %r", run.id, pipeline.id, pipeline.name)
    background.add_task(execute_run, require_id(run), after=after)
    return RunRead.model_validate(run)


@router.post("/{pipeline_id}/recover", status_code=202)
def recover_pipeline(
    pipeline_id: int,
    body: DateRange,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
) -> RunRead:
    """Reload a range of market dates (inclusive; ``end`` defaults to today) without moving
    the incremental cursors. Rows are merged, so recovering loaded days is harmless."""
    pipeline = _get_or_404(session, pipeline_id)
    if pipeline.source not in RECOVERABLE:
        raise HTTPException(422, f"Source {pipeline.source!r} has no recovery runs")
    if body.end is not None and body.end < body.start:
        raise HTTPException(422, "end is before start")
    run = create_run(session, pipeline, recover=body)
    log.info(
        "Queued recovery run %s for pipeline %r: %s..%s",
        run.id,
        pipeline.name,
        body.start,
        body.end,
    )
    background.add_task(execute_run, require_id(run))
    return RunRead.model_validate(run)
