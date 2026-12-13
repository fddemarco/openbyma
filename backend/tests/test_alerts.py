import dataclasses
import json
from collections.abc import Sequence
from typing import Any, Literal

import fastapi
import httpx
import pendulum
import polars as pl
import pytest
import sqlmodel
from fastapi.testclient import TestClient

from app import alerts, config, db, holdings, instruments, models, strategies, users, warehouse
from app.user_api.routers import alerts as alerts_router
from app.user_api.routers import summary as summary_router
from tests import portfolio_fixtures


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    prepared = portfolio_fixtures.prepare(client)
    app_of(prepared).dependency_overrides[alerts_router.get_today] = lambda: (
        portfolio_fixtures.TODAY
    )
    return prepared


Status = Literal["not_tracked", "waiting", "on_track", "failed"]


@dataclasses.dataclass
class FakeMailer:
    sent: list[tuple[str, str]] = dataclasses.field(default_factory=list)

    def send(self, subject: str, html: str, text: str, recipients: Sequence[str]) -> None:
        self.sent.append((subject, text))


def app_of(client: TestClient) -> fastapi.FastAPI:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    return app


def add_rule(client: TestClient, **fields: object) -> dict[str, Any]:
    response = client.post("/api/alerts/rules", json=fields)
    assert response.status_code == 201, response.text
    return response.json()


def hold_ggal(client: TestClient) -> None:
    response = client.post(
        "/api/holdings",
        json={
            "symbol": "GGAL",
            "sleeve": "local_stocks",
            "quantity": 10,
            "cost_price": 9000,
            "target_price": 7000,
        },
    )
    assert response.status_code == 201


def check(client: TestClient, send: bool = False) -> dict[str, Any]:
    response = client.post("/api/alerts/check", params={"send": send})
    assert response.status_code == 200, response.text
    return response.json()


def test_an_alert_fires_once_when_its_condition_starts(seeded: TestClient) -> None:
    rule = add_rule(seeded, condition="price_above", symbol=" ggal ", value=7000)
    assert rule["symbol"] == "GGAL" and rule["name"] == "GGAL: price at or above 7,000.00"
    first = check(seeded)
    (event,) = first["fired"]
    assert event["symbol"] == "GGAL" and event["observed"] == pytest.approx(7500)
    assert event["market_date"] == portfolio_fixtures.trading_days()[-1].isoformat()
    assert check(seeded)["fired"] == []
    assert seeded.get("/api/alerts/rules").json()[0]["holding"] == ["GGAL"]
    assert seeded.get("/api/alerts/unseen").json() == 1
    assert seeded.post("/api/alerts/events/seen", json=None).status_code == 204
    assert seeded.get("/api/alerts/unseen").json() == 0
    assert len(seeded.get("/api/alerts/events").json()) == 1


def test_changing_a_rule_rearms_it(seeded: TestClient) -> None:
    rule = add_rule(seeded, condition="price_above", symbol="GGAL", value=7000)
    check(seeded)
    changed = {**rule, "value": 7100}
    response = seeded.put(f"/api/alerts/rules/{rule['id']}", json=changed)
    assert response.json()["holding"] == [] and response.json()["value"] == 7100
    assert len(check(seeded)["fired"]) == 1
    assert seeded.delete(f"/api/alerts/rules/{rule['id']}").status_code == 204
    assert seeded.delete(f"/api/alerts/rules/{rule['id']}").status_code == 404


def test_rules_on_all_my_instruments(seeded: TestClient) -> None:
    hold_ggal(seeded)
    seeded.post("/api/instruments/watch", json={"symbol": "TLT", "market": "us"})
    add_rule(seeded, condition="strong_trend")
    add_rule(seeded, condition="trend_down")
    add_rule(seeded, condition="below_cost")
    add_rule(seeded, condition="target_hit")
    fired = check(seeded)["fired"]
    messages = sorted(event["message"] for event in fired)
    # GGAL rises to 7500: a strong trend, 16.7% under the 9000 cost and past its target;
    # TLT falls every day: its trend is down.
    assert [event["symbol"] for event in fired].count("GGAL") == 3
    assert any(message == "TLT: trend turns down (trend down)." for message in messages)
    assert seeded.get("/api/instruments").json()["instruments"][0]["alert_rules"] == 4
    summary = seeded.get("/api/instruments/GGAL").json()
    assert len(summary["rules"]) == 4 and len(summary["events"]) == 3


def test_rules_are_validated(seeded: TestClient) -> None:
    for body in (
        {"condition": "price_above", "symbol": "GGAL"},
        {"condition": "price_below", "value": 10},
        {"condition": "strategy_failed"},
        {"condition": "move_down", "value": -1},
        {"condition": "above_average", "value": 30},
    ):
        assert seeded.post("/api/alerts/rules", json=body).status_code == 422, body


def test_volume_spikes_and_moving_average_crosses(seeded: TestClient) -> None:
    hold_ggal(seeded)
    seeded.post("/api/instruments/watch", json={"symbol": "TLT", "market": "us"})
    last_day = portfolio_fixtures.trading_days()[-1]
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute(
            "UPDATE byma.candles SET volume = 5000 WHERE symbol = 'GGAL' AND trade_date = ?",
            [last_day],
        )
    for condition, value in (
        ("volume_spike", None),
        ("golden_cross", None),
        ("death_cross", None),
        ("above_average", 50),
        ("below_average", 200),
    ):
        add_rule(seeded, condition=condition, value=value)
    fired = sorted(event["message"] for event in check(seeded)["fired"])
    # GGAL rises every day (volume 1000, 5000 on the last day); TLT falls every day.
    assert fired == [
        "GGAL: 50-day average crosses above the 200-day (50-day 7,295.15, 200-day 6,668.06).",
        "GGAL: closes above its moving average of 50 days (close 7,500.00, 50-day average "
        "7,295.15).",
        "GGAL: volume spike of at least 3x (volume 5.0x the 20-session average).",
        "TLT: 50-day average crosses below the 200-day (50-day 78.46, 200-day 81.49).",
        "TLT: closes below its moving average of 200 days (close 77.50, 200-day average 81.49).",
    ]
    (line,) = [
        line
        for line in seeded.get("/api/instruments").json()["instruments"]
        if line["symbol"] == "GGAL"
    ]
    assert line["volume_ratio"] == pytest.approx(5)
    assert [item["days"] for item in line["moving_averages"]] == list(instruments.AVERAGE_DAYS)


def add_signals(positive: int, neutral: int, negative: int) -> None:
    frame = pl.DataFrame(
        {
            "symbol": ["GGAL"],
            "settlement": ["24HS"],
            "trade_date": [portfolio_fixtures.trading_days()[-1]],
            "signals_positive": [positive],
            "signals_neutral": [neutral],
            "signals_negative": [negative],
        }
    )
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA IF NOT EXISTS analytics")
        duck_cursor.register("frame", frame)
        duck_cursor.execute("CREATE TABLE analytics.indicators AS SELECT * FROM frame")
        duck_cursor.unregister("frame")


def test_alerts_on_the_indicator_signal_counts(seeded: TestClient) -> None:
    assert seeded.get("/api/alerts/options").json()["signals_available"] is False
    add_signals(1, 1, 4)
    options = seeded.get("/api/alerts/options").json()
    assert options["signals_available"] is True
    assert {preset["key"] for preset in options["presets"]} >= {"strong_trend", "big_fall"}
    hold_ggal(seeded)
    add_rule(seeded, condition="signals_mostly_negative")
    add_rule(seeded, condition="signals_mostly_positive")
    add_rule(seeded, condition="signals_negative", symbol="GGAL", value=5)
    (event,) = check(seeded)["fired"]
    assert "1 positive, 1 neutral, 4 negative" in event["message"]
    line = seeded.get("/api/instruments").json()["instruments"][0]
    assert (line["signals_positive"], line["signals_negative"]) == (1, 4)


def test_check_emails_the_alerts(seeded: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GMAIL_USER", "me@example.com")
    from app.config import get_settings

    get_settings.cache_clear()
    mailer = FakeMailer()
    app_of(seeded).dependency_overrides[summary_router.get_mailer] = lambda: mailer
    add_rule(seeded, condition="price_above", symbol="GGAL", value=7000)
    add_rule(seeded, condition="price_below", symbol="GGAL", value=8000, email=False)
    result = check(seeded, send=True)
    assert len(result["fired"]) == 2 and result["sent"] == 1
    assert result["channels"] == ["email"]
    ((subject, text),) = mailer.sent
    assert subject == "OpenBYMA: 1 new alert" and "GGAL: price at or above" in text
    get_settings.cache_clear()


def test_weekly_summary_lists_the_alerts(seeded: TestClient) -> None:
    add_rule(seeded, condition="price_above", symbol="GGAL", value=7000)
    add_rule(seeded, condition="price_below", symbol="GGAL", value=8000, email=False)
    spec = seeded.get("/api/summary/template").json()
    assert spec["sections"][0]["kind"] == "alerts"
    body = seeded.post("/api/summary/preview", json=spec).json()
    first = body["summary"]["sections"][0]
    assert first["alerts"] == [] and first["notes"] == ["No alert fired this week."]
    check(seeded)
    body = seeded.post("/api/summary/preview", json=spec).json()
    (event,) = body["summary"]["sections"][0]["alerts"]
    assert event["condition"] == "price_above"
    assert "GGAL: price at or above" in body["rendered"]["html"]
    assert "- 20" in body["rendered"]["text"]


def incubation(status: Status, *breaches: str) -> strategies.Incubation:
    return strategies.Incubation(
        key="mine", name="Mine", status=status, live_return=-0.2, breaches=list(breaches)
    )


def test_strategy_alerts_read_the_live_check() -> None:
    assert alerts.read_strategy(None) is None
    assert alerts.read_strategy(incubation("waiting")) is None
    on_track = alerts.read_strategy(incubation("on_track"))
    assert on_track is not None and not on_track.holds
    failed = alerts.read_strategy(incubation("failed", "Fell 20% from a high."))
    assert failed is not None and failed.holds and failed.detail == "Fell 20% from a high."


def test_strategy_rule_fires_through_the_checker(client: TestClient) -> None:
    rule = models.AlertRuleRead(
        id=1,
        name="",
        condition=models.AlertCondition.strategy_failed,
        strategy_key="mine",
        created_at=pendulum.now("UTC"),
        checked_at=None,
        holding=[],
    )
    judge = alerts.AlertEvaluator(
        instruments.InstrumentTracker(
            warehouse.get_warehouse(),
            holdings.Book(policy=holdings.Policy(), holdings=[], trades=[]),
            [],
        ),
        lambda key: incubation("failed", f"{key} trails SPY by 12%."),
    )
    holding, fired = judge.evaluate(rule, [])
    assert holding == ["mine"]
    assert fired[0].message == "mine: strategy fails its live check. mine trails SPY by 12%."
    assert judge.evaluate(rule, ["mine"])[1] == []


@dataclasses.dataclass
class FakeNotifier:
    name: str = "fake"
    fail: bool = False
    sent: list[list[models.AlertEventRead]] = dataclasses.field(default_factory=list)

    def channel(self) -> str:
        return self.name

    def send(self, events: list[models.AlertEventRead]) -> None:
        if self.fail:
            raise RuntimeError("down")
        self.sent.append(events)


def event(message: str = "GGAL: price at or above 7,000.00") -> models.AlertEventRead:
    return models.AlertEventRead.model_validate(
        {
            "id": 1,
            "rule_id": 1,
            "rule_name": "GGAL",
            "condition": "price_above",
            "symbol": "GGAL",
            "market_date": "2026-12-09",
            "observed": 7500.0,
            "message": message,
            "created_at": "2026-12-09T21:00:00Z",
            "seen": False,
        }
    )


def test_telegram_posts_the_plain_text_to_the_chat() -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    notifier = alerts.TelegramNotifier("123:abc", "42", "https://app.example", client)
    notifier.send([event()])
    (request,) = requests
    assert request.url.path == "/bot123:abc/sendMessage"
    body = json.loads(request.content)
    assert body["chat_id"] == "42"
    assert body["text"].startswith("OpenBYMA: 1 new alert")
    assert "GGAL: price at or above" in body["text"]
    assert "https://app.example/alerts" in body["text"]


def test_telegram_cuts_long_messages_and_reports_errors() -> None:
    texts: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        texts.append(json.loads(request.content)["text"])
        return httpx.Response(400, json={"ok": False, "description": "chat not found"})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    notifier = alerts.TelegramNotifier("123:abc", "42", client=client)
    with pytest.raises(RuntimeError, match="400"):
        notifier.send([event("x" * 100) for _ in range(100)])
    assert len(texts[0]) <= 4096 and texts[0].endswith("...")


def test_a_failing_channel_does_not_stop_the_others() -> None:
    broken, working = FakeNotifier("broken", fail=True), FakeNotifier("working")
    assert alerts.deliver([event()], [broken, working]) == ["working"]
    assert len(working.sent) == 1
    assert alerts.deliver([], [working]) == [] and len(working.sent) == 1


def test_configured_channels_follow_the_settings() -> None:
    assert alerts.configured(None, [], None, None) == []
    both = alerts.configured(FakeMailer(), ["me@example.com"], "123:abc", "42")
    assert [notifier.channel() for notifier in both] == ["email", "telegram"]
    assert alerts.configured(FakeMailer(), [], "123:abc", None) == []


def test_options_list_the_channels(seeded: TestClient) -> None:
    app_of(seeded).dependency_overrides[alerts_router.get_notifiers] = lambda: [
        FakeNotifier("telegram")
    ]
    assert seeded.get("/api/alerts/options").json()["channels"] == ["telegram"]


@dataclasses.dataclass
class FakeOutbox:
    notifier: "FakeNotifier"
    asked: list[str] = dataclasses.field(default_factory=list)

    def for_user(self, user: models.User) -> list[alerts.Notifier]:
        self.asked.append(user.email)
        return [self.notifier]


def test_everyone_s_alerts_are_checked_and_sent_after_a_load(seeded: TestClient) -> None:
    notifier = FakeNotifier("telegram")
    outbox = FakeOutbox(notifier)
    add_rule(seeded, condition="price_above", symbol="GGAL", value=7000)
    data = warehouse.get_warehouse()

    with sqlmodel.Session(db.get_engine()) as session:
        users.UserStore(session).ensure("idle@example.com")
        (checked,) = alerts.check_everyone(session, data, portfolio_fixtures.TODAY, outbox)
    assert checked.fired == 1 and checked.sent == 1 and checked.channels == ["telegram"]
    assert outbox.asked == [config.get_settings().local_user_email], "users without rules skip"
    ((sent,),) = notifier.sent
    assert sent.symbol == "GGAL"
    with sqlmodel.Session(db.get_engine()) as session:
        alerts.check_everyone(session, data, portfolio_fixtures.TODAY, outbox)
    assert len(notifier.sent) == 1, "an alert fires once, when its condition starts"
