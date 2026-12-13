import fastapi
import pendulum
import pydantic
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import config, db, etl, market, models, schedule, transform
from app.admin_api.routers import schedule as schedule_router

FRIDAY = pendulum.datetime(2026, 12, 11, tz=market.BUENOS_AIRES)
EVENING = pendulum.time(18, 30)


class Clock:
    """BYMA's calendar at a time the test moves."""

    def __init__(self, now: pendulum.DateTime) -> None:
        self.current = now
        self.calendar = market.MarketCalendar(
            clock=lambda: self.current, closed_days=market.BYMA.closed_days
        )


class FakeRunner:
    """Marks each run with the status queued for its pipeline."""

    def __init__(self, statuses: dict[str, models.RunStatus]) -> None:
        self.statuses = statuses
        self.calls: list[tuple[str, bool]] = []

    def __call__(self, run_id: int, after: etl.AfterRun | None) -> None:
        with new_session() as session:
            run = session.get(models.Run, run_id)
            assert run is not None
            pipeline = session.get(models.Pipeline, run.pipeline_id)
            assert pipeline is not None
            self.calls.append((pipeline.name, after is not None))
            run.status = self.statuses.get(pipeline.name, models.RunStatus.success)
            run.rows_loaded = 10
            run.error = "HTTP 503\ntraceback" if run.status is models.RunStatus.failed else None
            session.commit()


class FakeBuild:
    def __init__(self, success: bool = True) -> None:
        self.success = success
        self.calls = 0

    def __call__(self) -> transform.TransformResult:
        self.calls += 1
        node = {
            "node": "model.openbyma.dollar_rates",
            "status": "success" if self.success else "error",
        }
        return transform.TransformResult(success=self.success, results=[node])


def new_session() -> sqlmodel.Session:
    return sqlmodel.Session(db.get_engine())


def no_check(pipeline: models.Pipeline) -> None:
    pass


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    with new_session() as session:
        db.seed_pipelines(session)
    return client


def chain(
    clock: Clock, runner: FakeRunner | None = None, build: FakeBuild | None = None
) -> schedule.DailyChain:
    return schedule.DailyChain(
        new_session,
        after=no_check,
        run_pipeline=runner or FakeRunner({}),
        build=build or FakeBuild(),
        clock=clock.calendar,
    )


def test_the_chain_runs_candles_then_dbt_then_indicators(seeded: TestClient) -> None:
    runner, build = FakeRunner({}), FakeBuild()
    result = chain(Clock(FRIDAY.at(19)), runner, build).run()
    assert result.success and result.market_date == FRIDAY.date()
    assert [(step.name, step.status) for step in result.steps] == [
        ("byma-candles", "success"),
        ("dbt build", "success"),
        ("indicators", "success"),
    ]
    # The alert check runs once, after the indicators.
    assert runner.calls == [("byma-candles", False), ("indicators", True)]
    runs = seeded.get("/api/runs").json()
    assert {run["trigger"] for run in runs} == {"schedule"}


def test_the_chain_stops_at_the_first_failure(seeded: TestClient) -> None:
    build = FakeBuild()
    runner = FakeRunner({"byma-candles": models.RunStatus.failed})
    result = chain(Clock(FRIDAY.at(19)), runner, build).run()
    assert not result.success
    assert [step.status for step in result.steps] == ["failed", "skipped", "skipped"]
    assert result.steps[0].detail == "HTTP 503"
    assert build.calls == 0 and len(runner.calls) == 1

    failed_dbt = chain(Clock(FRIDAY.at(19)), FakeRunner({}), FakeBuild(success=False)).run()
    assert [step.status for step in failed_dbt.steps] == ["success", "failed", "skipped"]
    assert failed_dbt.steps[1].detail == "1 failed: model.openbyma.dollar_rates"


def test_a_partial_load_still_runs_the_rest(seeded: TestClient) -> None:
    runner = FakeRunner({"byma-candles": models.RunStatus.partial})
    result = chain(Clock(FRIDAY.at(19)), runner).run()
    assert result.success and result.steps[0].status == "partial"


def test_the_chain_needs_the_pipelines(client: TestClient) -> None:
    result = chain(Clock(FRIDAY.at(19))).run()
    assert result.steps[0].status == "failed" and "make seed" in result.steps[0].detail


def scheduler(clock: Clock, run_at: pendulum.Time | None = EVENING) -> schedule.DailyScheduler:
    return schedule.DailyScheduler(
        chain(clock),
        run_at,
        schedule.ran_on(new_session, clock.calendar),
        clock=clock.calendar,
    )


def test_the_scheduler_runs_once_per_trading_day_after_the_time(seeded: TestClient) -> None:
    clock = Clock(FRIDAY.at(17))
    daily = scheduler(clock)
    assert not daily.due() and daily.tick() is None
    assert daily.next_run() == FRIDAY.at(18, 30)
    clock.current = FRIDAY.at(20)
    assert daily.due()
    assert daily.next_run() == FRIDAY.at(20)
    result = daily.tick()
    assert result is not None and result.success
    assert not daily.due() and daily.tick() is None
    assert daily.next_run() == FRIDAY.add(days=3).at(18, 30)
    # After a restart, the runs stored that day keep it from running again.
    with new_session() as session:
        for run in session.exec(sqlmodel.select(models.Run)).all():
            run.started_at = FRIDAY.at(20).in_tz("UTC")
        session.commit()
    assert scheduler(clock).due() is False
    clock.current = FRIDAY.add(days=1).at(20)
    assert not daily.due()


def test_the_scheduler_skips_holidays_and_can_be_off(seeded: TestClient) -> None:
    holiday = pendulum.datetime(2026, 12, 8, 20, tz=market.BUENOS_AIRES)
    assert market.BYMA.holiday(holiday.date()) is not None
    clock = Clock(holiday)
    assert not scheduler(clock).due()
    assert scheduler(clock).next_run() == holiday.add(days=1).at(18, 30)
    off = scheduler(clock, run_at=None)
    assert not off.due() and off.next_run() is None
    off.start()
    assert off.thread is None


def test_schedule_status_and_run_now(seeded: TestClient) -> None:
    daily = scheduler(Clock(FRIDAY.at(17)))
    app = seeded.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[schedule_router.get_scheduler] = lambda: daily
    body = seeded.get("/api/schedule").json()
    assert body["enabled"] and body["run_at"] == "18:30" and body["running"] is False
    assert body["timezone"] == "America/Argentina/Buenos_Aires"
    assert pendulum.parse(body["next_run"]) == FRIDAY.at(18, 30)
    assert body["last"] is None
    assert seeded.post("/api/schedule/run").status_code == 202
    last = seeded.get("/api/schedule").json()["last"]
    assert last["success"] and [step["name"] for step in last["steps"]] == [
        "byma-candles",
        "dbt build",
        "indicators",
    ]
    assert last["steps"][0]["run_id"] is not None


def test_daily_run_at_is_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAILY_RUN_AT", "7:05")
    assert config.Settings().daily_run_at == "07:05"
    monkeypatch.setenv("DAILY_RUN_AT", "")
    assert config.Settings().daily_run_at is None
    monkeypatch.setenv("DAILY_RUN_AT", "25:00")
    with pytest.raises(pydantic.ValidationError):
        config.Settings()
    assert schedule.parse_time("18:30") == EVENING


def test_the_api_starts_no_scheduler_by_default(client: TestClient) -> None:
    assert schedule_router.get_scheduler().thread is None
