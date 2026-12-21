"""BYMA candles, then ``dbt build``, then the indicators: each step needs the one before,
so the chain stops at the first failure. An ``after`` hook, if given, runs once, after the
indicators."""

import logging
from collections.abc import Callable
from typing import Literal, Protocol

import pydantic
import sqlmodel
from pydantic_extra_types import pendulum_dt

from app import db, etl, market, models, transform

log = logging.getLogger(__name__)

CANDLES = "byma-candles"
DBT = "dbt build"
INDICATORS = "indicators"
StepStatus = Literal["success", "partial", "failed", "skipped"]


class PipelineRunner(Protocol):
    def __call__(self, run_id: int, after: etl.AfterRun | None) -> None: ...


class Step(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    name: str
    status: StepStatus
    detail: str = ""
    run_id: int | None = pydantic.Field(None, description="The pipeline run, on the Runs page")


class ChainResult(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    market_date: pendulum_dt.Date
    started_at: pendulum_dt.DateTime
    finished_at: pendulum_dt.DateTime | None = None
    success: bool = False
    steps: list[Step] = pydantic.Field(default_factory=list)


def execute(run_id: int, after: etl.AfterRun | None) -> None:
    etl.execute_run(run_id, after=after)


def first_line(text: str | None) -> str:
    return (text or "").strip().splitlines()[0] if (text or "").strip() else ""


class DailyChain:
    def __init__(
        self,
        new_session: Callable[[], sqlmodel.Session],
        after: etl.AfterRun | None = None,
        run_pipeline: PipelineRunner = execute,
        build: Callable[[], transform.TransformResult] = transform.build,
        clock: market.MarketClock = market.BYMA,
    ) -> None:
        self.new_session = new_session
        self.after = after
        self.run_pipeline = run_pipeline
        self.build = build
        self.clock = clock

    def run(self) -> ChainResult:
        market_date, started_at = self.clock.today(), self.clock.now()
        actions: list[tuple[str, Callable[[], Step]]] = [
            (CANDLES, lambda: self.pipeline_step(CANDLES, None)),
            (DBT, self.dbt_step),
            (INDICATORS, lambda: self.pipeline_step(INDICATORS, self.after)),
        ]
        steps: list[Step] = []
        for name, action in actions:
            if any(step.status == "failed" for step in steps):
                steps.append(Step(name=name, status="skipped", detail="An earlier step failed"))
                continue
            step = action()
            steps.append(step)
            if step.status == "failed":
                log.warning("Daily chain: %s failed: %s", name, step.detail)
            else:
                log.info("Daily chain: %s %s %s", name, step.status, step.detail)
        return ChainResult(
            market_date=market_date,
            started_at=started_at,
            finished_at=self.clock.now(),
            success=all(step.status in ("success", "partial") for step in steps),
            steps=steps,
        )

    def pipeline_step(self, name: str, after: etl.AfterRun | None) -> Step:
        with self.new_session() as session:
            pipeline = db.pipeline_by_name(session, name)
            if pipeline is None or not pipeline.enabled:
                return Step(
                    name=name,
                    status="failed",
                    detail=f"No enabled pipeline named {name!r} (`make seed` creates it)",
                )
            run_id = models.require_id(
                etl.create_run(session, pipeline, models.RunTrigger.schedule)
            )
        self.run_pipeline(run_id, after)
        with self.new_session() as session:
            run = session.get(models.Run, run_id)
            if run is None:
                return Step(name=name, status="failed", detail="The run disappeared", run_id=run_id)
            if run.status is models.RunStatus.success:
                status: StepStatus = "success"
            elif run.status is models.RunStatus.partial:
                status = "partial"
            else:
                status = "failed"
            detail = first_line(run.error) if status == "failed" else f"{run.rows_loaded or 0} rows"
            return Step(name=name, status=status, detail=detail, run_id=run_id)

    def dbt_step(self) -> Step:
        try:
            outcome = self.build()
        except transform.AlreadyRunning as error:
            return Step(name=DBT, status="failed", detail=str(error))
        failed = [row["node"] for row in outcome.results if row.get("status") in ("error", "fail")]
        if outcome.success:
            return Step(name=DBT, status="success", detail=f"{len(outcome.results)} nodes")
        detail = f"{len(failed)} failed: {', '.join(failed[:5])}" if failed else ""
        return Step(name=DBT, status="failed", detail=detail or first_line(outcome.error))


class RemoteChain:
    """The chain as one execution of the run job (``RUN_JOB``): ``start`` launches it and
    returns at once; the Runs page then shows each load. ``busy`` says why it can't start now
    (another run or job execution), or None."""

    def __init__(
        self,
        start: Callable[[], str],
        busy: Callable[[], str | None],
        clock: market.MarketClock = market.BYMA,
    ) -> None:
        self.start = start
        self.busy = busy
        self.clock = clock

    def run(self) -> ChainResult:
        market_date, started_at = self.clock.today(), self.clock.now()
        reason = self.busy()
        if reason is not None:
            step = Step(name="run job", status="failed", detail=reason)
        else:
            execution = self.start()
            name = execution.rsplit("/", 1)[-1] or "the run job"
            step = Step(name="run job", status="success", detail=f"Started {name}")
        log.info("Daily chain: %s %s", step.status, step.detail)
        return ChainResult(
            market_date=market_date,
            started_at=started_at,
            finished_at=self.clock.now(),
            success=step.status == "success",
            steps=[step],
        )
