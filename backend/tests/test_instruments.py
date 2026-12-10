from typing import Any

import pendulum
import pytest
from fastapi.testclient import TestClient

from app import instruments, models, warehouse
from tests import portfolio_fixtures

DAYS = portfolio_fixtures.trading_days()


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    return portfolio_fixtures.prepare(client)


def post(client: TestClient, path: str, **fields: object) -> dict[str, Any]:
    response = client.post(path, json=fields)
    assert response.status_code == 201, response.text
    return response.json()


def trade(
    day: pendulum.Date,
    side: str,
    quantity: float,
    price: float,
    fees: float = 0,
    cost_price: float | None = None,
) -> models.TradeRead:
    return models.TradeRead(
        id=int(price),
        trade_date=day,
        symbol="GGAL",
        side=models.TradeSide(side),
        quantity=quantity,
        price=price,
        fees=fees,
        cost_price=cost_price,
    )


def test_ledger_uses_the_average_cost() -> None:
    day = pendulum.date(2026, 3, 2)
    book = instruments.Ledger(
        "GGAL",
        [
            trade(day, "buy", 10, 100, fees=10),
            trade(day.add(days=1), "buy", 10, 200),
            trade(day.add(days=30), "sell", 5, 300, fees=5),
        ],
    )
    position = book.position()
    # Cost 3010 for 20 units: 150.5 each; selling 5 at 300 realizes 5 x 149.5 - 5.
    assert position.quantity == 15
    assert position.average_cost() == pytest.approx(150.5)
    assert position.realized == pytest.approx(742.5)
    (closed,) = book.closed()
    assert closed.held_days == 30
    assert closed.gain_return == pytest.approx(742.5 / (5 * 150.5))


def test_ledger_takes_the_cost_saved_on_a_sell() -> None:
    day = pendulum.date(2026, 3, 2)
    book = instruments.Ledger("GGAL", [trade(day, "sell", 2, 120, cost_price=100)])
    assert book.position().realized == pytest.approx(40)
    assert book.position().quantity == 0


def test_ledger_history_marks_to_the_closes() -> None:
    day = pendulum.date(2026, 3, 2)
    book = instruments.Ledger(
        "GGAL", [trade(day, "buy", 10, 100), trade(day.add(days=2), "sell", 10, 130)]
    )
    closes = [
        instruments.Close(trade_date=day.subtract(days=1), close=90),
        instruments.Close(trade_date=day, close=110),
        instruments.Close(trade_date=day.add(days=1), close=120),
        instruments.Close(trade_date=day.add(days=2), close=130),
    ]
    points = book.history(closes)
    assert [point.result for point in points] == [100, 200, 300]
    assert points[-1].quantity == 0 and points[-1].realized == 300


def test_trend_and_strong_trend_follow_the_summary_rules() -> None:
    rising = [instruments.Close(trade_date=DAYS[-1], close=300 - i) for i in range(260)]
    found = instruments.snapshot_of("X", models.Market.byma, rising)
    assert found.trend == "up"
    assert found.above_long_average and found.long_average_rising
    assert found.from_high == 0
    assert found.returns[0].days == 5 and found.returns[0].value == pytest.approx(300 / 295 - 1)
    assert found.returns[-1].value == pytest.approx(300 / 48 - 1)
    short = instruments.snapshot_of("X", models.Market.byma, rising[:30])
    assert short.trend is None and short.long_average_rising is None
    assert short.returns[-1].value is None
    assert instruments.trend_of([1.0] * 10) is None


def fill(client: TestClient) -> None:
    post(
        client,
        "/api/holdings",
        symbol="GGAL",
        kind="byma",
        sleeve="local_stocks",
        quantity=100,
        cost_price=6000,
        bought_on=DAYS[100].isoformat(),
        target_price=7000,
    )
    post(
        client,
        "/api/holdings/trades",
        trade_date=DAYS[50].isoformat(),
        symbol="AAPL",
        side="buy",
        quantity=10,
        price=10_000,
    )
    post(
        client,
        "/api/holdings/trades",
        trade_date=DAYS[250].isoformat(),
        symbol="AAPL",
        side="sell",
        quantity=10,
        price=15_000,
        fees=100,
    )
    post(client, "/api/instruments/watch", symbol=" spy ", market="us", note="core ETF")


def test_my_instruments_list_holdings_trades_and_the_watchlist(seeded: TestClient) -> None:
    fill(seeded)
    body = seeded.get("/api/instruments").json()
    lines = {line["symbol"]: line for line in body["instruments"]}
    assert list(lines) == ["GGAL", "AAPL", "SPY"]
    ggal, aapl, spy = lines["GGAL"], lines["AAPL"], lines["SPY"]
    assert ggal["status"] == "held" and ggal["trend"] == "up"
    assert ggal["close"] == pytest.approx(7500)
    assert ggal["unrealized"] == pytest.approx(150_000)
    assert ggal["unrealized_return"] == pytest.approx(0.25)
    assert aapl["status"] == "closed" and aapl["realized"] == pytest.approx(49_900)
    assert aapl["market_value"] is None
    assert spy["status"] == "watching" and spy["currency"] == "USD" and spy["note"] == "core ETF"
    assert body["signals_available"] is False and ggal["signals_positive"] is None
    (ars,) = [total for total in body["totals"] if total["currency"] == "ARS"]
    assert ars["result"] == pytest.approx(199_900)
    assert body["closed_trades"][0]["symbol"] == "AAPL"


def seed_dollar_rates(skip_last: int = 0) -> None:
    """The MEP follows the fixtures' CCL, so GGAL (5 dollars x CCL) is flat in dollars."""
    days = DAYS[: len(DAYS) - skip_last]
    rows = ", ".join(
        f"(DATE '{day.isoformat()}', {portfolio_fixtures.ccl(index)}, NULL)"
        for index, day in enumerate(days)
    )
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA IF NOT EXISTS marts")
        duck_cursor.execute(
            "CREATE TABLE marts.dollar_rates (trade_date DATE, mep DOUBLE, ccl DOUBLE)"
        )
        duck_cursor.execute(f"INSERT INTO marts.dollar_rates VALUES {rows}")


def test_pesos_instruments_have_returns_in_dollars(seeded: TestClient) -> None:
    fill(seeded)
    seed_dollar_rates()
    body = seeded.get("/api/instruments").json()
    lines = {line["symbol"]: line for line in body["instruments"]}
    ggal, spy = lines["GGAL"], lines["SPY"]
    assert ggal["close_usd"] == pytest.approx(5)
    assert ggal["daily_return"] > 0
    assert ggal["daily_return_usd"] == pytest.approx(0)
    assert ggal["market_value_usd"] == pytest.approx(500)
    assert spy["close_usd"] is None and spy["daily_return_usd"] is None
    assert body["dollar_rate"]["mep"] == pytest.approx(1500)
    assert body["dollar_rate"]["trade_date"] == DAYS[-1].isoformat()
    assert body["market_value_usd"] == pytest.approx(500)

    summary = seeded.get("/api/instruments/GGAL").json()
    year = summary["returns"][-1]
    assert year["days"] == 252 and year["value"] > 0.3
    assert [item["value"] for item in summary["returns_usd"]] == pytest.approx([0, 0, 0, 0])
    assert seeded.get("/api/instruments/SPY", params={"market": "us"}).json()["returns_usd"] == []


def test_days_without_a_rate_use_the_last_one(seeded: TestClient) -> None:
    fill(seeded)
    seed_dollar_rates(skip_last=10)
    body = seeded.get("/api/instruments").json()
    (ggal,) = [line for line in body["instruments"] if line["symbol"] == "GGAL"]
    last_rate = portfolio_fixtures.ccl(len(DAYS) - 11)
    assert ggal["close_usd"] == pytest.approx(7500 / last_rate)
    assert body["dollar_rate"]["trade_date"] == DAYS[-11].isoformat()


def test_in_dollars_carries_the_latest_rate_forward() -> None:
    day = pendulum.date(2026, 3, 2)
    closes = [
        instruments.Close(trade_date=day.add(days=offset), close=close)
        for offset, close in ((3, 300), (2, 200), (1, 100), (0, 50))
    ]
    rates = [
        instruments.DollarRate(trade_date=day.add(days=1), mep=100),
        instruments.DollarRate(trade_date=day.add(days=2), mep=None, ccl=110),
        instruments.DollarRate(trade_date=day.add(days=3), mep=150),
    ]
    dollars = instruments.in_dollars(closes, rates)
    assert [(row.trade_date.day, row.close) for row in dollars] == [(5, 2), (4, 2), (3, 1)]


def test_tracked_symbols_without_prices(seeded: TestClient) -> None:
    fill(seeded)
    tracked = {row["symbol"]: row for row in seeded.get("/api/instruments/tracked").json()}
    assert list(tracked) == ["GGAL", "AAPL", "SPY"]
    assert tracked["GGAL"]["held"] and tracked["GGAL"]["watched_id"] is None
    assert not tracked["AAPL"]["held"]
    assert tracked["SPY"]["market"] == "us" and tracked["SPY"]["watched_id"] is not None


def test_summary_tab_has_the_history_and_trades(seeded: TestClient) -> None:
    fill(seeded)
    body = seeded.get("/api/instruments/aapl").json()
    assert body["tracked"] is True and body["line"]["status"] == "closed"
    assert len(body["trades"]) == 2 and body["closed_trades"][0]["gain"] == pytest.approx(49_900)
    history = body["history"]
    assert history[0]["trade_date"] == DAYS[50].isoformat()
    assert history[-1]["quantity"] == 0 and history[-1]["result"] == pytest.approx(49_900)
    assert [item["days"] for item in body["returns"]] == list(instruments.HORIZONS)
    held = seeded.get("/api/instruments/GGAL").json()
    assert held["history"][0]["trade_date"] == DAYS[100].isoformat()
    assert held["history"][-1]["result"] == pytest.approx(150_000)


def test_summary_of_an_untracked_instrument(seeded: TestClient) -> None:
    body = seeded.get("/api/instruments/TLT", params={"market": "us"}).json()
    assert body["tracked"] is False and body["watched_id"] is None
    assert body["line"]["close"] is not None and body["history"] == []


def test_watchlist_add_update_and_remove(seeded: TestClient) -> None:
    first = post(seeded, "/api/instruments/watch", symbol="ggal")
    again = post(seeded, "/api/instruments/watch", symbol="GGAL", note="bank")
    assert again["id"] == first["id"] and again["note"] == "bank"
    assert seeded.post("/api/instruments/watch", json={"symbol": " "}).status_code == 422
    assert seeded.delete(f"/api/instruments/watch/{first['id']}").status_code == 204
    assert seeded.delete(f"/api/instruments/watch/{first['id']}").status_code == 404
    assert seeded.get("/api/instruments").json()["instruments"] == []


def test_converter_takes_each_trade_at_the_rate_of_its_day() -> None:
    day = pendulum.date(2026, 3, 2)
    converter = instruments.Converter(
        [
            instruments.DollarRate(trade_date=day, mep=1000),
            instruments.DollarRate(trade_date=day.add(days=10), mep=2000),
        ]
    )
    assert converter.rate_on(day.subtract(days=1)) is None
    assert converter.rate_on(day.add(days=5)) == 1000
    assert converter.rate_on() == 2000
    sell = trade(day.add(days=12), "sell", 2, 4000, fees=20, cost_price=1000).model_copy(
        update={"bought_on": day}
    )
    dollars = converter.trade_in(sell, models.Currency.USD)
    assert dollars is not None and dollars.currency is models.Currency.USD
    # The sell at the later rate, its cost at the rate of the day the lot was bought.
    assert (dollars.price, dollars.fees, dollars.cost_price) == (2, 0.01, 1)
    back = converter.trade_in(dollars, models.Currency.ARS)
    assert back is not None and back.price == pytest.approx(4000)
    early = trade(day.subtract(days=1), "buy", 1, 100)
    assert converter.trades_in([early, sell], models.Currency.USD) is None
    assert converter.trades_in([early], models.Currency.ARS) == [early]


def test_costs_and_results_in_dollars_at_the_mep_of_each_day(seeded: TestClient) -> None:
    fill(seeded)
    seed_dollar_rates()
    body = seeded.get("/api/instruments").json()
    lines = {line["symbol"]: line for line in body["instruments"]}
    ggal, aapl, spy = lines["GGAL"], lines["AAPL"], lines["SPY"]
    ggal_cost = 6000 / portfolio_fixtures.ccl(100)
    assert ggal["average_cost_usd"] == pytest.approx(ggal_cost)
    assert ggal["unrealized_usd"] == pytest.approx((5 - ggal_cost) * 100)
    assert ggal["realized_usd"] == 0
    aapl_gain = (
        15_000 / portfolio_fixtures.ccl(250) - 10_000 / portfolio_fixtures.ccl(50)
    ) * 10 - 100 / portfolio_fixtures.ccl(250)
    assert aapl["realized_usd"] == pytest.approx(aapl_gain)
    assert aapl["result_usd"] == pytest.approx(aapl_gain)
    assert aapl["unrealized_usd"] is None and aapl["average_cost_usd"] is None
    assert spy["result_usd"] is None
    total = body["total_usd"]
    assert total["currency"] == "USD"
    assert total["market_value"] == pytest.approx(500)
    assert total["cost"] == pytest.approx(ggal_cost * 100)
    assert total["result"] == pytest.approx((5 - ggal_cost) * 100 + aapl_gain)
    (closed,) = body["closed_trades"]
    assert closed["gain"] == pytest.approx(49_900) and closed["gain_usd"] == pytest.approx(
        aapl_gain
    )

    summary = seeded.get("/api/instruments/AAPL").json()
    assert summary["history_usd"][-1]["result"] == pytest.approx(aapl_gain)
    assert summary["history_usd"][0]["trade_date"] == DAYS[50].isoformat()
    held = seeded.get("/api/instruments/GGAL").json()
    assert held["history_usd"][-1]["result"] == pytest.approx((5 - ggal_cost) * 100)


def test_dollar_trades_on_a_pesos_line_are_valued_in_pesos(seeded: TestClient) -> None:
    seed_dollar_rates()
    post(
        seeded,
        "/api/holdings/trades",
        trade_date=DAYS[10].isoformat(),
        symbol="GGAL",
        side="buy",
        quantity=10,
        price=5,
        currency="USD",
    )
    (ggal,) = seeded.get("/api/instruments").json()["instruments"]
    assert ggal["average_cost"] == pytest.approx(5 * portfolio_fixtures.ccl(10))
    assert ggal["unrealized"] == pytest.approx(10 * (7500 - 5 * portfolio_fixtures.ccl(10)))
    # GGAL is flat in dollars, so bought with dollars it neither gained nor lost.
    assert ggal["average_cost_usd"] == pytest.approx(5)
    assert ggal["result_usd"] == pytest.approx(0)


def test_no_dollar_results_without_rates(seeded: TestClient) -> None:
    fill(seeded)
    body = seeded.get("/api/instruments").json()
    assert body["total_usd"] is None
    assert all(line["result_usd"] is None for line in body["instruments"][:2])
    assert body["closed_trades"][0]["gain_usd"] is None
    assert seeded.get("/api/instruments/AAPL").json()["history_usd"] == []


def test_volume_ratio_skips_no_trade_sessions() -> None:
    day = pendulum.date(2026, 3, 2)
    rows = [
        instruments.Close(trade_date=day.subtract(days=offset), close=100, volume=volume)
        for offset, volume in enumerate([300] + [100, 0] * 10)
    ]
    found = instruments.snapshot_of("X", models.Market.byma, rows)
    assert found.volume_ratio == pytest.approx(3)
    assert [item.days for item in found.moving_averages] == [10, 20]
    assert instruments.snapshot_of("X", models.Market.byma, rows[:5]).volume_ratio is None
    thin = [rows[0], *[row.model_copy(update={"volume": 0}) for row in rows[1:]]]
    assert instruments.snapshot_of("X", models.Market.byma, thin).volume_ratio is None
