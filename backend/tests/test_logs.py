import logging
import sqlite3
import threading

import pytest
import responses
from sqlalchemy import create_engine

from app import db
from app.logs import MAX_RUN_WARNINGS, capture_warnings, configure_logging
from tests.byma_fixtures import PREFIX, FakeByma


def test_capture_collects_app_warnings_from_any_thread():
    log = logging.getLogger("app.etl.test")
    with capture_warnings() as warnings:
        log.warning("first")
        log.info("not captured: below WARNING")
        log.error("an error counts too")
        logging.getLogger("dlt").warning("not captured: outside the app logger")
        t = threading.Thread(target=lambda: log.warning("from a worker thread"))
        t.start()
        t.join()
        assert warnings == []  # filled when the block exits
    assert warnings == ["first", "an error counts too", "from a worker thread"]


def test_capture_dedupes_and_caps():
    log = logging.getLogger("app.etl.test")
    with capture_warnings() as warnings:
        for _ in range(3):
            log.warning("same %s", "thing")
        for i in range(MAX_RUN_WARNINGS + 10):
            log.warning("distinct %d", i)
    assert warnings[0] == "same thing (x3)"
    assert len(warnings) == MAX_RUN_WARNINGS
    assert warnings[-1] == "... and 12 more warnings (see logs)"


def test_capture_stops_after_block():
    with capture_warnings() as warnings:
        pass
    logging.getLogger("app.x").warning("later")
    assert warnings == []


def test_configure_logging_is_idempotent_and_writes_file(tmp_path, monkeypatch):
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


# --- Run.warnings end to end -------------------------------------------------


@pytest.fixture
def rsps():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as r:
        yield r


def _run(client, params, source="byma_candles"):
    pid = client.post(
        "/api/pipelines",
        json={"name": "p", "source": source, "dataset": "byma", "params": params},
    ).json()["id"]
    run_id = client.post(f"/api/pipelines/{pid}/run").json()["id"]
    return client.get(f"/api/runs/{run_id}").json()


def test_run_stores_warnings(client, rsps):
    fake = FakeByma(rsps)
    for k in "ohlcv":
        fake.daily[k][1] = 0
    run = _run(client, {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0})
    assert run["status"] == "success"
    assert run["rows_loaded"] == 4
    assert run["warnings"] == [
        "GGAL 24HS D: dropped 1 all-zero bar(s) (no prices, no volume) on 2026-09-17"
    ]
    assert client.get("/api/runs").json()[0]["warnings"] == run["warnings"]


def test_clean_run_has_empty_warnings(client, rsps):
    FakeByma(rsps)
    run = _run(client, {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0})
    assert run["status"] == "success" and run["warnings"] == []


def test_failed_run_keeps_earlier_warnings_but_not_the_failure(client, rsps):
    rsps.post(PREFIX + "etf", json=[])  # warning: no rows
    rsps.post(PREFIX + "cedears", status=400, body="bad")  # then a hard failure
    run = _run(client, {"panels": ["etf", "cedears"], "delay": 0}, source="byma_snapshots")
    assert run["status"] == "failed"
    assert "HTTP 400" in run["error"]
    assert run["warnings"] == ["BYMA returned no rows for panel etf"]


# --- additive SQLite columns ---------------------------------------------------


def test_init_db_adds_missing_columns_to_existing_sqlite(tmp_path, monkeypatch):
    path = tmp_path / "app.sqlite"
    with sqlite3.connect(path) as con:  # a Run table from before `warnings` existed
        con.executescript(
            """
            create table pipeline (id integer primary key, name varchar, source varchar,
                dataset varchar, enabled boolean, params json, created_at datetime);
            create table run (id integer primary key, pipeline_id integer, status varchar,
                started_at datetime, finished_at datetime, rows_loaded integer, error varchar);
            insert into run (id, pipeline_id, status) values (1, 1, 'success');
            """
        )
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(db, "get_engine", lambda: engine)
    db.init_db()
    db.init_db()  # second call is a no-op

    with sqlite3.connect(path) as con:
        cols = {r[1]: r for r in con.execute("pragma table_info(run)")}
        assert cols["warnings"][3] == 1  # NOT NULL
        assert con.execute("select warnings from run where id = 1").fetchall() == [("[]",)]


def test_add_missing_columns_refuses_not_null_without_default(tmp_path):
    from sqlalchemy import Column, Integer, MetaData, Table

    engine = create_engine(f"sqlite:///{tmp_path / 'x.sqlite'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("create table run (id integer primary key)")
    meta = MetaData()
    Table(
        "run", meta, Column("id", Integer, primary_key=True), Column("n", Integer, nullable=False)
    )
    with pytest.raises(RuntimeError, match="make clean"):
        db.add_missing_columns(engine, meta)
