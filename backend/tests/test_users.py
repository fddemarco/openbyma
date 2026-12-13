"""Each user sees and changes only their own data; admins alone use the admin routes."""

from collections.abc import Mapping
from pathlib import Path

import fastapi
import pytest
import sqlalchemy
import sqlmodel
from fastapi import testclient

from app import admin_api, config, db, identity, models, user_api, users

USER_HEADER = "x-test-user"
ANA = {USER_HEADER: "ana@example.com"}
BRUNO = {USER_HEADER: "bruno@example.com"}


class HeaderAuthenticator:
    """Stands in for IAP: the caller is whoever the test header names."""

    def identify(self, headers: Mapping[str, str]) -> identity.Identity:
        email = headers.get(USER_HEADER)
        if not email:
            raise identity.AuthenticationError("No test user")
        subject = headers.get("x-test-subject")
        return identity.Identity(email=email.lower(), subject=subject)


@pytest.fixture
def two_users(client: testclient.TestClient) -> testclient.TestClient:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    app.dependency_overrides[identity.get_authenticator] = HeaderAuthenticator
    return client


HOLDING = {"symbol": "GGAL", "sleeve": "local_stocks", "quantity": 10, "cost_price": 9000}
TRADE = {"trade_date": "2026-01-05", "symbol": "GGAL", "side": "buy", "quantity": 1, "price": 1}


def test_each_user_sees_only_their_own_data(two_users: testclient.TestClient) -> None:
    client = two_users
    holding = client.post("/api/holdings", json=HOLDING, headers=ANA)
    assert holding.status_code == 201, holding.text
    assert client.post("/api/holdings/trades", json=TRADE, headers=ANA).status_code == 201
    assert client.post("/api/instruments/watch", json={"symbol": "YPFD"}, headers=ANA).is_success
    rule = client.post(
        "/api/alerts/rules",
        json={"condition": "price_above", "symbol": "GGAL", "value": 1},
        headers=ANA,
    )
    assert rule.status_code == 201, rule.text
    policy = client.get("/api/holdings/policy", headers=ANA).json()
    policy["benchmark"] = "QQQ"
    assert client.put("/api/holdings/policy", json=policy, headers=ANA).is_success

    for path in ("/api/holdings", "/api/holdings/trades", "/api/alerts/rules"):
        assert len(client.get(path, headers=ANA).json()) == 1, path
        assert client.get(path, headers=BRUNO).json() == [], path
    assert client.get("/api/instruments/tracked", headers=BRUNO).json() == []
    assert client.get("/api/holdings/policy", headers=BRUNO).json()["benchmark"] != "QQQ"
    assert client.get("/api/me", headers=BRUNO).json()["email"] == "bruno@example.com"


def test_nobody_reaches_another_user_s_rows_by_id(two_users: testclient.TestClient) -> None:
    client = two_users
    holding_id = client.post("/api/holdings", json=HOLDING, headers=ANA).json()["id"]
    trade_id = client.post("/api/holdings/trades", json=TRADE, headers=ANA).json()["id"]
    watched_id = client.post("/api/instruments/watch", json={"symbol": "YPFD"}, headers=ANA)
    rule_id = client.post(
        "/api/alerts/rules", json={"condition": "move_up", "symbol": "GGAL"}, headers=ANA
    ).json()["id"]

    attempts = [
        client.put(f"/api/holdings/{holding_id}", json=HOLDING, headers=BRUNO),
        client.delete(f"/api/holdings/{holding_id}", headers=BRUNO),
        client.delete(f"/api/holdings/trades/{trade_id}", headers=BRUNO),
        client.delete(f"/api/instruments/watch/{watched_id.json()['id']}", headers=BRUNO),
        client.put(f"/api/alerts/rules/{rule_id}", json={"condition": "move_down"}, headers=BRUNO),
        client.delete(f"/api/alerts/rules/{rule_id}", headers=BRUNO),
    ]
    assert [response.status_code for response in attempts] == [404] * len(attempts)
    assert len(client.get("/api/holdings", headers=ANA).json()) == 1
    assert client.get("/api/alerts/rules", headers=ANA).json()[0]["condition"] == "move_up"


def test_two_users_may_use_the_same_strategy_key(two_users: testclient.TestClient) -> None:
    for caller in (ANA, BRUNO):
        with sqlmodel.Session(db.get_engine()) as session:
            user = users.UserStore(session).ensure(caller[USER_HEADER])
            session.add(
                models.StrategyRow(key="mine", strategy={}, user_id=models.require_id(user))
            )
            session.commit()
    with sqlmodel.Session(db.get_engine()) as session:
        rows = session.exec(sqlmodel.select(models.StrategyRow)).all()
    assert len(rows) == 2


def test_settings_are_per_user(two_users: testclient.TestClient) -> None:
    client = two_users
    saved = client.put(
        "/api/me/settings",
        json={"telegram_chat_id": " 42 ", "email_recipients": ["a@x.com", " a@x.com", ""]},
        headers=ANA,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["telegram_chat_id"] == "42"
    assert saved.json()["email_recipients"] == ["a@x.com"]
    assert client.get("/api/me", headers=BRUNO).json()["telegram_chat_id"] is None
    bad = client.put("/api/me/settings", json={"email_recipients": ["nope"]}, headers=ANA)
    assert bad.status_code == 422
    with sqlmodel.Session(db.get_engine()) as session:
        bruno = users.UserStore(session).by_email("bruno@example.com")
        assert bruno is not None and users.recipients(bruno) == ["bruno@example.com"]


def test_requests_without_an_identity_are_refused(two_users: testclient.TestClient) -> None:
    assert two_users.get("/api/holdings").status_code == 401
    assert two_users.get("/api/pipelines").status_code == 401
    assert two_users.get("/api/health").status_code == 200, "the startup probe has no IAP"


def test_an_address_stays_with_its_first_google_account(two_users: testclient.TestClient) -> None:
    first = {**ANA, "x-test-subject": "accounts.google.com:1"}
    other = {**ANA, "x-test-subject": "accounts.google.com:2"}
    assert two_users.get("/api/me", headers=first).status_code == 200
    assert two_users.get("/api/me", headers=first).status_code == 200
    assert two_users.get("/api/me", headers=other).status_code == 403


def test_only_admins_use_the_admin_routes(
    two_users: testclient.TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTH_MODE", "iap")
    monkeypatch.setenv("IAP_AUDIENCE", "/projects/1/locations/r/services/s")
    monkeypatch.setenv("ADMIN_EMAILS", "Ana@example.com")
    config.get_settings.cache_clear()
    try:
        assert two_users.get("/api/pipelines", headers=ANA).status_code == 200
        assert two_users.get("/api/pipelines", headers=BRUNO).status_code == 403
        assert two_users.post("/api/transform/run", headers=BRUNO).status_code == 403
        assert two_users.post("/api/sync/push", headers=BRUNO).status_code == 403
        assert two_users.get("/api/holdings", headers=BRUNO).status_code == 200
    finally:
        monkeypatch.delenv("AUTH_MODE")
        config.get_settings.cache_clear()


def test_no_admin_list_means_no_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.admin_api import access

    monkeypatch.setenv("AUTH_MODE", "iap")
    monkeypatch.setenv("ADMIN_EMAILS", "")
    config.get_settings.cache_clear()
    try:
        with pytest.raises(fastapi.HTTPException) as refused:
            access.require_admin(identity.Identity(email="ana@example.com"))
        assert refused.value.status_code == 403
    finally:
        monkeypatch.delenv("AUTH_MODE")
        config.get_settings.cache_clear()


def test_rows_saved_before_sign_in_go_to_the_owner(tmp_path: Path) -> None:
    engine = sqlmodel.create_engine(f"sqlite:///{tmp_path / 'app.sqlite'}")
    db.init_db(engine)
    with sqlmodel.Session(engine) as session:
        session.add(models.Holding(symbol="GGAL", sleeve="local_stocks", quantity=1))
        session.add(models.AlertRule(condition=models.AlertCondition.move_up))
        session.commit()
        assert users.claim_legacy_rows(session, None) == 0
        assert users.claim_legacy_rows(session, "Owner@Example.com") == 2
        owner = users.UserStore(session).by_email("owner@example.com")
        assert owner is not None
        rows = session.exec(sqlmodel.select(models.Holding)).all()
        assert [row.user_id for row in rows] == [owner.id]
        assert users.claim_legacy_rows(session, "owner@example.com") == 0


def test_a_database_from_before_users_is_upgraded(tmp_path: Path) -> None:
    engine = sqlmodel.create_engine(f"sqlite:///{tmp_path / 'app.sqlite'}")
    with engine.begin() as connection:
        connection.execute(
            sqlalchemy.text(
                "CREATE TABLE strategyrow (id INTEGER PRIMARY KEY, key VARCHAR NOT NULL, "
                "strategy JSON, updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            sqlalchemy.text("CREATE UNIQUE INDEX ix_strategyrow_key ON strategyrow (key)")
        )
        connection.execute(
            sqlalchemy.text(
                "INSERT INTO strategyrow (key, strategy, updated_at) "
                "VALUES ('mine', '{}', '2026-01-01')"
            )
        )
    db.init_db(engine)
    with sqlmodel.Session(engine) as session:
        users.claim_legacy_rows(session, "ana@example.com")
        bruno = users.UserStore(session).ensure("bruno@example.com")
        session.add(models.StrategyRow(key="mine", strategy={}, user_id=bruno.id))
        session.commit()
        assert len(session.exec(sqlmodel.select(models.StrategyRow)).all()) == 2
        session.add(models.StrategyRow(key="mine", strategy={}, user_id=bruno.id))
        with pytest.raises(sqlalchemy.exc.IntegrityError):
            session.commit()
    indexes = {
        index["name"]: index for index in sqlalchemy.inspect(engine).get_indexes("strategyrow")
    }
    assert not indexes["ix_strategyrow_key"]["unique"]
    assert indexes["uq_strategyrow_user_key"]["unique"]


def test_every_table_with_a_user_id_is_listed_as_owned() -> None:
    with_owner = {
        table.name
        for table in sqlmodel.SQLModel.metadata.sorted_tables
        if "user_id" in table.columns
    }
    assert with_owner == set(models.OWNED_TABLES)


def test_the_real_apps_do_not_serve_each_other_s_routes() -> None:
    admin_paths = set(admin_api.create_app().openapi()["paths"])
    user_paths = set(user_api.create_app().openapi()["paths"])
    assert admin_paths & user_paths == {"/api/health"}
    assert "/api/pipelines" in admin_paths and "/api/pipelines" not in user_paths
    assert "/api/holdings" in user_paths and "/api/holdings" not in admin_paths


def test_a_shared_database_waits_for_owner_email() -> None:
    local_file = config.Settings(local_user_email="Me@Example.com")
    assert local_file.legacy_owner() == "me@example.com"
    shared = config.Settings(database_url="postgresql://neon/db")
    assert shared.legacy_owner() is None, "a laptop must not hand Neon's data to its local user"
    assert (
        config.Settings(database_url="postgresql://neon/db", owner_email="A@x.com").legacy_owner()
        == "a@x.com"
    )
    assert config.Settings(auth_mode="iap").legacy_owner() is None


def test_the_user_app_can_keep_its_own_warehouse(tmp_path: Path) -> None:
    settings = config.Settings(data_dir=tmp_path, warehouse_dir=tmp_path / "user")
    assert settings.duckdb_path() == tmp_path / "user" / "warehouse.duckdb"
    assert settings.dlt_dir() == tmp_path / "user" / "dlt"
    assert settings.sqlite_path() == tmp_path / "app.sqlite", "the app database stays shared"
