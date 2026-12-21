"""Moving data between this machine, the published snapshot and the weekly job."""

import logging
from collections.abc import Callable

import fastapi
import httpx
import pydantic
import sqlmodel

from app import config, db, models, storage
from app.admin_api import launch

router = fastapi.APIRouter(prefix="/sync", tags=["sync"])
log = logging.getLogger(__name__)


class SyncStatus(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    dataset: str | None
    database: str  # "sqlite" or "postgres"
    workflow_dispatch: bool


class WorkflowRequest(pydantic.BaseModel):
    sources: str = pydantic.Field("both", pattern="^(byma|yahoo|both)$")
    recover: models.DateRange | None = None


class ErrorDetail(pydantic.BaseModel):
    detail: str


NOT_CONFIGURED: dict[int | str, dict[str, object]] = {
    409: {"model": ErrorDetail, "description": "A setting is missing in .env"}
}


def configured[T](factory: Callable[[], T]) -> Callable[[], T]:
    """A dependency that answers 409 with the missing setting instead of a 500."""

    def dependency() -> T:
        try:
            return factory()
        except storage.StorageNotConfiguredError as error:
            raise fastapi.HTTPException(409, str(error)) from None

    return dependency


get_snapshot = configured(storage.get_snapshot)
get_dispatcher = configured(storage.get_dispatcher)


def dataset_of(settings: config.Settings) -> str | None:
    if settings.gcs_bucket:
        return f"gs://{settings.gcs_bucket}/{settings.gcs_prefix}"
    return settings.hf_dataset


@router.get("")
def status() -> SyncStatus:
    settings = config.get_settings()
    return SyncStatus(
        dataset=dataset_of(settings),
        database="postgres" if settings.database_url else "sqlite",
        workflow_dispatch=bool(settings.weekly_job or settings.github_dispatch_token),
    )


@router.post("/pull", responses=NOT_CONFIGURED)
def pull(
    snapshot: storage.Snapshot = fastapi.Depends(get_snapshot),
) -> storage.SnapshotReport:
    """Replace the local warehouse with the published snapshot (waits for a running pipeline)."""
    return snapshot.restore()


@router.post("/push", responses=NOT_CONFIGURED)
def push(
    snapshot: storage.Snapshot = fastapi.Depends(get_snapshot),
) -> storage.SnapshotReport:
    """Publish the local warehouse as the snapshot (the weekly workflow then starts from it)."""
    return snapshot.publish("Published from the app")


@router.post("/workflow", status_code=202, responses=NOT_CONFIGURED)
def start_workflow(
    body: WorkflowRequest,
    dispatcher: storage.WorkflowDispatcher = fastapi.Depends(get_dispatcher),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    job: storage.RunJob | None = fastapi.Depends(launch.get_run_job),
) -> None:
    """Start the weekly workflow now, optionally as a recovery run over a date range
    (409 while a run or job execution hasn't finished)."""
    launch.ensure_idle(session, job)
    recover = body.recover
    inputs = storage.WorkflowInputs(
        sources=body.sources,
        recover_from=recover.start.isoformat() if recover else "",
        recover_to=recover.end.isoformat() if recover and recover.end else "",
    )
    try:
        dispatcher.dispatch(inputs)
    except httpx.HTTPStatusError as error:
        raise fastapi.HTTPException(
            502, f"{error.request.url.host} answered HTTP {error.response.status_code}"
        ) from None
