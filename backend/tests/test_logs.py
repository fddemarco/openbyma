import logging
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import responses
import sqlmodel
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import db
from app.logs import (
    INCOMPLETE,
    MAX_RUN_WARNINGS,
    WarningCollector,
    capture_warnings,
    configure_logging,
)
from tests.byma_fixtures import PREFIX, FakeByma


def test_capture_collects_app_warnings_from_any_thread() -> None:
    log = logging.getLogger("app.etl.test")
    with capture_warnings() as run_log:
        log.warning("first")
        log.info("not captured: below WARNING")
        log.error("an error counts too")
        logging.getLogger("dlt").warning("not captured: outside the app logger")
        worker = threading.Thread(target=lambda: log.warning("from a worker thread"))
        worker.start()
        worker.join()
        assert run_log.warnings == []
    assert run_log.warnings == ["first", "an error counts too", "from a worker thread"]
    assert not run_log.incomplete


def test_capture_dedupes_and_caps() -> None:
    log = logging.getLogger("app.etl.test")
    with capture_warnings() as run_log:
        for _ in range(3):
            log.warning("same %s", "thing")
        for i in range(MAX_RUN_WARNINGS + 10):
            log.warning("distinct %d", i)
    assert run_log.warnings[0] == "same thing (x3)"
    assert len(run_log.warnings) == MAX_RUN_WARNINGS
    assert run_log.warnings[-1] == "... and 12 more warnings (see logs)"


def test_collector_survives_bad_format_args() -> None:
    collector = WarningCollector()
    record = logging.LogRecord("app.x", logging.WARNING, __file__, 1, "%d items", ("x",), None)
    collector.emit(record)
    assert collector.messages() == ["%d items"]


def test_capture_stops_after_block() -> None:
    with capture_warnings() as run_log:
        pass
    logging.getLogger("app.x").warning("later", extra=INCOMPLETE)
    assert run_log.warnings == []
    assert not run_log.incomplete


def test_capture_flags_incomplete_data() -> None:
    log = logging.getLogger("app.etl.test")
    with capture_warnings() as run_log:
        log.warning("GGAL skipped", extra=INCOMPLETE)
    assert run_log.warnings == ["GGAL skipped"]
    assert run_log.incomplete


def test_configure_logging_is_idempotent_and_writes_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import get_settings

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        configure_logging("DEBUG")
        configure_logging("INFO")
        app_logger = logging.getLogger("app")
        assert app_logger.level == logging.INFO
        assert sum(h.get_name() == "openbyma" for h in app_logger.handlers) == 1
        assert (
            sum(h.get_name() == "openbyma" for h in logging.getLogger().handlers) <= 1
        )  # skipped when another root handler exists
        logging.getLogger("app.test").info("hello file")
        for h in app_logger.handlers:
            h.flush()
        assert "INFO    app.test: hello file" in (tmp_path / "logs" / "app.log").read_text()
    finally:
        for h in list(logging.getLogger("app").handlers):
            if h.get_name() == "openbyma":
                logging.getLogger("app").removeHandler(h)
                h.close()
        get_settings.cache_clear()


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def _run_pipeline(client: TestClient, params: dict[str, Any]) -> dict[str, Any]:
    pipeline_id = client.post(
        "/api/pipelines",
        json={"name": "p", "source": "byma_candles", "dataset": "byma", "params": params},
    ).json()["id"]
    run_id = client.post(f"/api/pipelines/{pipeline_id}/run").json()["id"]
    return client.get(f"/api/runs/{run_id}").json()


def test_run_stores_warnings(client: TestClient, api_mock: responses.RequestsMock) -> None:
    fake = FakeByma(api_mock)
    for k in "ohlcv":
        fake.daily[k][1] = 0
    run = _run_pipeline(client, {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0})
    assert run["status"] == "success"
    assert run["rows_loaded"] == 10  # 4 bars + 3 instruments + their 3 names
    assert run["warnings"] == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-17"
    ]
    assert client.get("/api/runs").json()[0]["warnings"] == run["warnings"]


def test_clean_run_has_empty_warnings(client: TestClient, api_mock: responses.RequestsMock) -> None:
    FakeByma(api_mock)
    run = _run_pipeline(client, {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0})
    assert run["status"] == "success" and run["warnings"] == []


def test_run_with_a_skipped_series_is_partial(
    client: TestClient, api_mock: responses.RequestsMock
) -> None:
    fake = FakeByma(api_mock)
    fake.failing = {"YPFD 24HS": 503}
    params = {
        "symbols": ["GGAL", "YPFD"],
        "start_date": "2026-09-01",
        "delay": 0,
        "retry_attempts": 1,
    }
    run = _run_pipeline(client, params)
    assert run["status"] == "partial"
    assert run["warnings"] == [
        "YPFD 24HS D: BYMA answered HTTP 503 after retries; series skipped until the next run"
    ]


def test_failed_run_keeps_earlier_warnings_but_not_the_failure(
    client: TestClient, api_mock: responses.RequestsMock
) -> None:
    api_mock.post(PREFIX + "etf", json=[])
    api_mock.post(PREFIX + "cedears", status=400, body="bad")
    params = {"panels": ["etf", "cedears"], "delay": 0, "retry_attempts": 1}
    run = _run_pipeline(client, params)
    assert run["status"] == "failed"
    assert "HTTP 400" in run["error"]
    assert run["warnings"] == ["BYMA returned no rows for panel etf"]


def test_init_db_adds_missing_columns_to_existing_sqlite(tmp_path: Path) -> None:
    path = tmp_path / "app.sqlite"
    with sqlite3.connect(path) as connection:  # a Run table from before `warnings` existed
        connection.executescript(
            """
            create table pipeline (id integer primary key, name varchar, source varchar,
                dataset varchar, enabled boolean, params json, created_at datetime);
            create table run (id integer primary key, pipeline_id integer, status varchar,
                started_at datetime, finished_at datetime, rows_loaded integer, error varchar);
            insert into run (id, pipeline_id, status) values (1, 1, 'success');
            """
        )
    engine = create_engine(f"sqlite:///{path}")
    db.init_db(engine)
    db.init_db(engine)

    with sqlite3.connect(path) as connection:
        columns = {r[1]: r for r in connection.execute("pragma table_info(run)")}
        assert columns["warnings"][3] == 1
        assert connection.execute("select warnings from run where id = 1").fetchall() == [("[]",)]


def test_add_missing_columns_refuses_not_null_without_default(tmp_path: Path) -> None:
    from sqlalchemy import Column, Integer, MetaData, Table

    engine = create_engine(f"sqlite:///{tmp_path / 'x.sqlite'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("create table run (id integer primary key)")
    metadata = MetaData()
    Table(
        "run",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("n", Integer, nullable=False),
    )
    with pytest.raises(RuntimeError, match="make clean"):
        db.add_missing_columns(engine, metadata)


def test_enum_statements_add_every_value_of_native_enums() -> None:
    statements = db.enum_statements(sqlmodel.SQLModel.metadata)
    assert "ALTER TYPE \"alertcondition\" ADD VALUE IF NOT EXISTS 'volume_spike'" in statements
    assert "ALTER TYPE \"market\" ADD VALUE IF NOT EXISTS 'us'" in statements


def test_enum_values_are_left_alone_on_sqlite(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'x.sqlite'}")
    db.add_missing_enum_values(engine)
