import dataclasses
import pathlib
import re
from collections.abc import Sequence
from typing import Any

import fastapi
import numpy as np
import pendulum
import polars as pl
import pytest
import typer.testing
from fastapi.testclient import TestClient

from app import config, summary, warehouse
from app.user_api.routers import summary as summary_router

TODAY = pendulum.date(2026, 12, 8)
DAYS = 260


def trading_days() -> list[pendulum.Date]:
    days: list[pendulum.Date] = []
    day = pendulum.date(2025, 12, 1)
    while len(days) < DAYS:
        if day.day_of_week not in (pendulum.SATURDAY, pendulum.SUNDAY):
            days.append(day)
        day = day.add(days=1)
    return days


def price_paths() -> dict[str, np.ndarray]:
    """AAA and BBB share a factor and part in the last 10 days; CCC jumps and DDD follows."""
    generator = np.random.default_rng(7)
    market = generator.normal(0, 0.01, DAYS)
    pair = generator.normal(0, 0.012, DAYS)
    jump = generator.normal(0, 0.01, DAYS)
    jump[-10:] += 0.02
    log_returns = {
        "SPY": market,
        "AAA": pair + generator.normal(0, 0.003, DAYS),
        "BBB": pair + generator.normal(0, 0.003, DAYS),
        "CCC": jump + generator.normal(0, 0.002, DAYS),
        "DDD": jump + generator.normal(0, 0.002, DAYS),
        "EEE": generator.normal(0, 0.01, DAYS),
        "GLD": generator.normal(0, 0.008, DAYS),
    }
    log_returns["AAA"][-10:] += 0.012
    return {symbol: 100 * np.exp(np.cumsum(path)) for symbol, path in log_returns.items()}


def seed_warehouse() -> None:
    days = trading_days()
    rows = [
        (symbol, day, float(price), 2_000_000)
        for symbol, prices in price_paths().items()
        for day, price in zip(days, prices, strict=True)
    ]
    candles = pl.DataFrame(rows, schema=["symbol", "trade_date", "close", "volume"], orient="row")
    fundamentals = pl.DataFrame(
        [
            ("CCC", "Technology", "Software", 0.10, 25.0, 0.6, 0.2, 50.0),
            ("AAA", "Technology", "Semiconductors", 0.10, 45.0, 0.6, 0.2, 50.0),
            ("BBB", "Financial Services", "Banks - Diversified", 0.05, -3.0, None, 0.1, 80.0),
        ],
        schema=[
            "symbol",
            "sector",
            "industry",
            "revenue_growth",
            "forward_pe",
            "gross_margin",
            "operating_margin",
            "debt_to_equity",
        ],
        orient="row",
    )
    earnings = pl.DataFrame(
        [
            ("CCC", pendulum.datetime(2026, 12, 3, 21), 1.0, 1.3, 30.0),
            ("EEE", pendulum.datetime(2026, 12, 2, 21), 1.0, 0.9, -10.0),
            ("AAA", pendulum.datetime(2026, 12, 15, 21), 2.0, None, None),
            ("BBB", pendulum.datetime(2027, 2, 1, 21), 2.0, None, None),
        ],
        schema=["symbol", "earnings_at", "eps_estimate", "eps_reported", "surprise_pct"],
        orient="row",
    )
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA yahoo")
        for name, frame in (
            ("candles", candles),
            ("fundamentals", fundamentals),
            ("earnings", earnings),
        ):
            duck_cursor.register("frame", frame)
            duck_cursor.execute(f"CREATE TABLE yahoo.{name} AS SELECT * FROM frame")
            duck_cursor.unregister("frame")
        duck_cursor.execute("ALTER TABLE yahoo.fundamentals ADD COLUMN as_of DATE")
        duck_cursor.execute("UPDATE yahoo.fundamentals SET as_of = DATE '2026-12-05'")


@dataclasses.dataclass
class Sent:
    subject: str
    html: str
    text: str
    recipients: Sequence[str]


@dataclasses.dataclass
class FakeMailer:
    sent: list[Sent] = dataclasses.field(default_factory=list)

    def send(self, subject: str, html: str, text: str, recipients: Sequence[str]) -> None:
        self.sent.append(Sent(subject, html, text, recipients))


def app_of(client: TestClient) -> fastapi.FastAPI:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    return app


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    seed_warehouse()
    app_of(client).dependency_overrides[summary_router.get_today] = lambda: TODAY
    return client


def preview(client: TestClient, **criteria: object) -> dict[str, Any]:
    spec = client.get("/api/summary/template").json()
    spec["criteria"] |= {"min_dollar_volume": 0, **criteria}
    response = client.post("/api/summary/preview", json=spec)
    assert response.status_code == 200, response.text
    return response.json()


def section(body: dict[str, Any], kind: str) -> dict[str, Any]:
    return next(item for item in body["summary"]["sections"] if item["kind"] == kind)


def test_summary_sections_from_the_warehouse(seeded: TestClient) -> None:
    body = preview(seeded)
    assert body["summary"]["as_of"] == trading_days()[-1].isoformat()

    overview = section(body, "overview")["assets"]
    assert [asset["symbol"] for asset in overview] == ["SPY", "GLD"]
    assert len(overview[0]["returns"]) == 4

    groups = section(body, "notable")["groups"]
    leaders = [group["leader"]["symbol"] for group in groups]
    assert leaders[0] in ("CCC", "DDD")
    assert {member["symbol"] for member in groups[0]["members"]} == {"CCC", "DDD"} - {leaders[0]}
    assert "GLD" not in leaders  # ETFs are left out of the movers by default

    (pair,) = section(body, "divergence")["divergences"]
    assert (pair["leader"], pair["laggard"]) == ("AAA", "BBB")
    assert pair["correlation"] > 0.8
    assert pair["z_score"] >= 2

    earnings = section(body, "earnings")
    assert [row["symbol"] for row in earnings["recent_earnings"]] == ["CCC", "EEE"]
    assert [row["symbol"] for row in earnings["upcoming_earnings"]] == ["AAA"]

    fundamentals = section(body, "fundamentals")
    lines = {line["symbol"]: line for line in fundamentals["fundamentals"]}
    assert set(lines) == {"AAA", "BBB", "CCC"}  # movers that have fundamentals
    assert lines["CCC"]["profile"] == "Technology and communication"
    assert (lines["CCC"]["passed"], lines["CCC"]["known"]) == (4, 4)
    assert (lines["AAA"]["passed"], lines["AAA"]["known"]) == (3, 4)  # forward P/E 45
    assert lines["BBB"]["profile"] == "Banks"
    assert [line["symbol"] for line in fundamentals["screen"]] == ["CCC"]  # all pass, trend up

    spreads = section(body, "spreads")
    assert spreads["spreads"]["cheapest"] == []
    assert spreads["notes"] == ["Nothing met the criteria this week."]

    rendered = body["rendered"]
    assert rendered["subject"].startswith("OpenBYMA weekly summary, ")
    assert "AAA" in rendered["html"] and "Correlated pairs that diverge" in rendered["text"]
    assert summary.PALETTE.ink in rendered["html"] and "OpenBYMA</td>" in rendered["html"]
    assert 0 < rendered["minutes"] < 10


def test_disabled_sections_and_other_criteria(seeded: TestClient) -> None:
    spec = seeded.get("/api/summary/template").json()
    spec["sections"] = [s | {"enabled": s["kind"] == "notable"} for s in spec["sections"]]
    spec["criteria"] |= {"min_dollar_volume": 0, "include_etfs": True, "notable_by": "volume"}
    spec["subject"] = "Week of {date}"
    body = seeded.post("/api/summary/preview", json=spec).json()
    assert [item["kind"] for item in body["summary"]["sections"]] == ["notable"]
    assert body["rendered"]["subject"] == f"Week of {trading_days()[-1].isoformat()}"


def test_liquidity_filter_empties_the_movers(seeded: TestClient) -> None:
    body = preview(seeded, min_dollar_volume=1e12)
    assert section(body, "notable")["groups"] == []
    assert section(body, "divergence")["notes"] == ["Nothing met the criteria this week."]


def test_without_data(client: TestClient) -> None:
    body = preview(client)
    assert section(body, "overview")["notes"] == ["No Yahoo candles loaded yet."]
    assert body["rendered"]["words"] > 0


def test_template_is_saved_and_reset(client: TestClient) -> None:
    spec = client.get("/api/summary/template").json()
    kinds = [s["kind"] for s in spec["sections"]][:4]
    assert kinds == ["alerts", "allocation", "positions", "overview"]
    spec["intro"] = "Hello"
    spec["profiles"][0]["checks"][0]["value"] = 2.5
    assert client.put("/api/summary/template", json=spec).status_code == 200
    saved = client.get("/api/summary/template").json()
    assert saved["intro"] == "Hello"
    assert saved["profiles"][0]["checks"][0]["value"] == 2.5
    assert client.delete("/api/summary/template").json()["intro"] == ""
    assert client.get("/api/summary/template").json()["intro"] == ""
    spec["criteria"]["notable_by"] = "astrology"
    assert client.put("/api/summary/template", json=spec).status_code == 422


def test_send_needs_gmail(seeded: TestClient) -> None:
    assert seeded.get("/api/summary/options").json()["mail_configured"] is False
    assert seeded.post("/api/summary/send").status_code == 409


def test_send_mails_the_saved_template(seeded: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GMAIL_USER", "sender@example.com")
    from app.config import get_settings

    get_settings.cache_clear()
    mailer = FakeMailer()
    app_of(seeded).dependency_overrides[summary_router.get_mailer] = lambda: mailer
    options = seeded.get("/api/summary/options").json()
    assert options["mail_configured"] is True
    assert options["recipients"] == [get_settings().local_user_email], "your sign-in address"
    assert "forward_pe" in options["metrics"]
    seeded.put("/api/me/settings", json={"email_recipients": ["inbox@example.com"]})
    result = seeded.post("/api/summary/send").json()
    assert result["recipients"] == ["inbox@example.com"]
    (sent,) = mailer.sent
    assert sent.subject == result["subject"]
    assert "<html>" in sent.html and "Notable movers" in sent.text
    get_settings.cache_clear()


def profile_key(sector: str | None, industry: str | None, growth: float | None) -> str | None:
    profile = summary.profile_for(summary.default_template().profiles, sector, industry, growth)
    return profile.key if profile else None


def test_profiles_match_in_order() -> None:
    assert profile_key("Financial Services", "Banks - Regional", 0.3) == "banks"
    assert profile_key("Financial Services", "Insurance", 0.0) == "value"
    assert profile_key("Technology", "Software", 0.3) == "growth"
    assert profile_key("Technology", "Software", None) == "tech"
    assert profile_key(None, None, None) == "value"


def test_cli_prints_the_summary_and_refuses_to_send_without_gmail(
    client: TestClient, tmp_path: pathlib.Path
) -> None:
    from scripts import users as users_cli

    seed_warehouse()
    runner = typer.testing.CliRunner()
    out = tmp_path / "summary.html"
    email = config.get_settings().local_user_email
    printed = runner.invoke(users_cli.cli, ["summary", "--user", email, "--out", str(out)])
    assert printed.exit_code == 0, printed.output
    assert "Notable movers" in printed.output
    assert "<html>" in out.read_text()
    refused = runner.invoke(users_cli.cli, ["summary", "--send"])
    assert refused.exit_code == 1
    unknown = runner.invoke(users_cli.cli, ["summary", "--user", "nobody@example.com"])
    assert unknown.exit_code != 0


def test_admin_emails_are_comma_separated_and_lowercase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_EMAILS", "A@example.com, b@example.com")
    assert config.Settings().admin_emails == ["a@example.com", "b@example.com"]
    monkeypatch.setenv("ADMIN_EMAILS", "")
    assert config.Settings().admin_emails == []


def test_email_colors_come_from_the_identity_palette() -> None:
    template = pathlib.Path(summary.__file__).parent / "templates" / "email.html.jinja"
    assert re.findall(r"#[0-9a-fA-F]{6}", template.read_text()) == []
    assert summary.tone(0.02) == summary.PALETTE.gain
    assert summary.tone(-0.02) == summary.PALETTE.loss
    assert summary.tone(None) == summary.tone(0) == summary.PALETTE.ink_2


def test_email_changes_carry_an_arrow_besides_their_color() -> None:
    assert summary.arrow(0.02) == "\u25b2 "
    assert summary.arrow(-0.02) == "\u25bc "
    assert summary.arrow(0) == summary.arrow(None) == ""
