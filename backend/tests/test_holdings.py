from typing import Any

import pendulum
import pytest
from fastapi.testclient import TestClient

from app import holdings
from tests import portfolio_fixtures

BOUGHT = portfolio_fixtures.trading_days()[99]


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    return portfolio_fixtures.prepare(client)


def add(client: TestClient, **fields: object) -> dict[str, Any]:
    response = client.post("/api/holdings", json=fields)
    assert response.status_code == 201, response.text
    return response.json()


def fill(client: TestClient) -> None:
    add(
        client,
        symbol="aapl",
        kind="byma",
        sleeve="cedears",
        quantity=100,
        bought_on=BOUGHT.isoformat(),
        target_price=1,
        thesis="Services keep growing",
    )
    add(
        client,
        symbol="GGAL",
        kind="byma",
        sleeve="local_stocks",
        quantity=100,
        bought_on=BOUGHT.isoformat(),
    )
    add(
        client, symbol="SPY", kind="us", sleeve="cedears", quantity=10, bought_on=BOUGHT.isoformat()
    )
    add(client, symbol="USD", kind="cash", sleeve="cash", quantity=1000, currency="USD")
    add(
        client,
        symbol="AL30",
        kind="other",
        sleeve="bonds",
        quantity=1000,
        currency="USD",
        manual_price=0.6,
    )


def test_holdings_crud_and_validation(client: TestClient) -> None:
    created = add(client, symbol=" ggal ", sleeve="local_stocks", quantity=10)
    assert created["symbol"] == "GGAL" and created["kind"] == "byma"
    updated = client.put(
        f"/api/holdings/{created['id']}", json={"symbol": "YPFD", "sleeve": "x", "quantity": 5}
    )
    assert updated.json()["symbol"] == "YPFD"
    assert (
        client.post("/api/holdings", json={"symbol": "A", "sleeve": "x", "quantity": 0}).status_code
        == 422
    )
    assert client.delete(f"/api/holdings/{created['id']}").status_code == 204
    assert client.delete(f"/api/holdings/{created['id']}").status_code == 404
    assert client.get("/api/holdings").json() == []


def test_policy_is_saved_and_validated(client: TestClient) -> None:
    policy = client.get("/api/holdings/policy").json()
    assert sum(sleeve["target"] for sleeve in policy["sleeves"]) == pytest.approx(1)
    policy["band"] = 0.1
    policy["review_months"] = [12, 6, 6]
    saved = client.put("/api/holdings/policy", json=policy).json()
    assert saved["review_months"] == [6, 12]
    assert client.get("/api/holdings/policy").json()["band"] == 0.1
    policy["sleeves"][0]["target"] = 0.9
    response = client.put("/api/holdings/policy", json=policy)
    assert response.status_code == 422 and "add up" in response.text


def test_review_splits_returns_and_checks_the_policy(seeded: TestClient) -> None:
    fill(seeded)
    policy = seeded.get("/api/holdings/policy").json()
    policy["planned_buys"] = ["AAPL", "MSFT"]
    seeded.put("/api/holdings/policy", json=policy)
    seeded.post(
        "/api/holdings/trades",
        json={
            "trade_date": "2026-12-02",
            "symbol": "AAPL",
            "side": "sell",
            "quantity": 10,
            "price": 20000,
            "currency": "ARS",
            "fees": 0,
            "cost_price": 15000,
        },
    )
    review = seeded.get("/api/holdings/review").json()
    assert review["notes"] == []
    lines = {line["symbol"]: line for line in review["positions"]}
    days = len(portfolio_fixtures.trading_days()) - 1
    us_growth = 1.001 ** (days - 99) - 1
    ccl_growth = portfolio_fixtures.ccl(days) / portfolio_fixtures.ccl(99) - 1
    aapl = lines["AAPL"]
    assert aapl["usd_return"] == pytest.approx(us_growth)
    assert aapl["ccl_effect"] == pytest.approx(ccl_growth)
    assert aapl["peso_return"] == pytest.approx((1 + us_growth) * (1 + ccl_growth) - 1)
    assert aapl["excess_return"] == pytest.approx(us_growth - (1.0005 ** (days - 99) - 1))
    assert aapl["target_hit"] and aapl["name"] == "Apple Inc."
    assert aapl["consensus_adjusted"] == pytest.approx(300 / (200 * 1.001**days) - 1 - 0.15)
    assert aapl["dividend_tax_usd"] == pytest.approx(aapl["value_usd"] * 0.025 * 0.30)
    assert lines["GGAL"]["usd_return"] == pytest.approx(0, abs=1e-9)
    assert lines["SPY"]["dividend_yield"] is None  # below the 2% floor
    assert lines["USD"]["usd_return"] is None

    allocation = review["allocation"]
    assert allocation["ccl"] == pytest.approx(1500)
    total = sum(line["value_usd"] for line in review["positions"])
    assert allocation["total_usd"] == pytest.approx(total)
    sleeves = {sleeve["key"]: sleeve for sleeve in allocation["sleeves"]}
    assert sleeves["cash"]["value_usd"] == pytest.approx(1000)
    assert sleeves["bonds"]["value_usd"] == pytest.approx(600)
    assert not allocation["review_due"] and allocation["next_review"] == "2027-06-01"
    assert all(sleeve["trade_usd"] is None for sleeve in sleeves.values())
    breaches = {(breach["scope"], breach["name"]) for breach in allocation["breaches"]}
    assert ("position", "AAPL") in breaches and ("sector", "Technology") in breaches
    assert ("position", "SPY") not in breaches  # a core index fund
    assert allocation["usd_share"] == pytest.approx((total - lines["GGAL"]["value_usd"]) / total)

    discipline = review["discipline"]
    assert discipline["month_trades"] == 1
    assert discipline["realized_winners"] == 1
    assert discipline["realized_gains_usd"] == pytest.approx(10 * 5000 / 1500)
    routes = {route["byma_symbol"]: route for route in discipline["routes"]}
    assert routes["AAPL"]["gap_to_median"] == pytest.approx(0) and not routes["AAPL"]["expensive"]
    assert routes["MSFT"]["gap_to_median"] is None


def test_review_without_holdings_or_prices(client: TestClient) -> None:
    review = client.get("/api/holdings/review").json()
    assert review["allocation"] is None and review["positions"] == []
    assert review["notes"] == ["No holdings entered yet: add them on the Holdings page."]
    add(client, symbol="GGAL", sleeve="local_stocks", quantity=10)
    notes = client.get("/api/holdings/review").json()["notes"]
    assert any("No price for GGAL" in note for note in notes)


def test_trades_crud(client: TestClient) -> None:
    trade = {"trade_date": "2026-12-01", "symbol": "ggal", "side": "buy", "quantity": 1, "price": 5}
    created = client.post("/api/holdings/trades", json=trade).json()
    assert created["symbol"] == "GGAL" and created["currency"] == "ARS"
    assert len(client.get("/api/holdings/trades").json()) == 1
    assert client.delete(f"/api/holdings/trades/{created['id']}").status_code == 204
    assert client.delete(f"/api/holdings/trades/{created['id']}").status_code == 404


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (pendulum.date(2026, 12, 3), pendulum.date(2026, 12, 1)),
        (pendulum.date(2026, 12, 8), pendulum.date(2027, 6, 1)),
        (pendulum.date(2026, 7, 1), pendulum.date(2026, 12, 1)),
    ],
)
def test_next_review(today: pendulum.Date, expected: pendulum.Date) -> None:
    assert holdings.next_review(today, [6, 12]) == expected
    assert holdings.next_review(today, []) is None


def test_rules_are_named_and_explained(client: TestClient) -> None:
    rules = client.get("/api/holdings/rules").json()
    assert len(rules) == 12
    assert len({rule["key"] for rule in rules}) == 12
    assert all(rule["logic"] and rule["evidence"] and rule["references"] for rule in rules)


def test_summary_shows_the_portfolio_sections(seeded: TestClient) -> None:
    fill(seeded)
    spec = seeded.get("/api/summary/template").json()
    body = seeded.post("/api/summary/preview", json=spec).json()
    sections = {section["kind"]: section for section in body["summary"]["sections"]}
    assert sections["allocation"]["allocation"]["total_usd"] > 0
    assert [line["symbol"] for line in sections["positions"]["positions"]][0] == "AAPL"
    assert sections["discipline"]["discipline"]["month_trades"] == 0
    html = body["rendered"]["html"]
    assert "Your allocation" in html and "reached your target" in html
    assert "Watchlist" not in html or "not a buy list" in html
    assert "AAPL" in body["rendered"]["text"]


def test_saved_templates_get_the_new_sections(client: TestClient) -> None:
    spec = client.get("/api/summary/template").json()
    spec["sections"] = [s for s in spec["sections"] if s["kind"] in ("overview", "notable")]
    client.put("/api/summary/template", json=spec)
    kinds = [s["kind"] for s in client.get("/api/summary/template").json()["sections"]]
    assert kinds[:5] == ["alerts", "allocation", "positions", "overview", "notable"]
    assert {"discipline", "strategies", "spreads"} <= set(kinds)
