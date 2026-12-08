import pytest
from fastapi.testclient import TestClient

from app import warehouse


def seed(client: TestClient) -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute(
            "CREATE TABLE byma.candles (symbol TEXT, resolution TEXT, trade_date DATE, "
            "close DOUBLE, volume BIGINT)"
        )
        # Pesos prices imply a CCL of 1500 (AAPL), 1450 (KO) and 1600 (MSFT) on the 4th;
        # MSFT didn't trade in pesos on the 5th, and the US had no session that day.
        duck_cursor.execute(
            """
            INSERT INTO byma.candles VALUES
              ('AAPL', 'D', '2026-12-03', 15000, 100), ('AAPL', 'D', '2026-12-04', 15000, 100),
              ('AAPLD', 'D', '2026-12-04', 10.5, 10),
              ('KO', 'D', '2026-12-04', 29000, 50),
              ('MSFT', 'D', '2026-12-04', 24000, 20), ('MSFT', 'D', '2026-12-05', 24500, 0),
              ('AAPL', 'D', '2026-12-05', 15100, 100)
            """
        )
        duck_cursor.execute("CREATE SCHEMA yahoo")
        duck_cursor.execute(
            "CREATE TABLE yahoo.candles (symbol TEXT, trade_date DATE, close DOUBLE)"
        )
        duck_cursor.execute(
            """
            INSERT INTO yahoo.candles VALUES
              ('AAPL', '2026-12-03', 200), ('AAPL', '2026-12-04', 200),
              ('KO', '2026-12-04', 100), ('MSFT', '2026-12-04', 450)
            """
        )
    for symbol, ratio in (("AAPL", 20), ("KO", 5), ("MSFT", 30), ("NVDA", None)):
        body = {"us_symbol": symbol, "ratio": ratio, "ratio_estimated": False}
        client.put(f"/api/cedears/mapping/{symbol}", json=body)


def test_spreads_on_the_latest_common_day(client: TestClient) -> None:
    seed(client)
    table = client.get("/api/cedears/spreads").json()
    assert table["trade_date"] == "2026-12-04"
    assert table["median_ccl"] == pytest.approx(1500)
    assert table["unpriced"] == 1  # NVDA has no ratio
    rows = {row["byma_symbol"]: row for row in table["spreads"]}
    assert [row["byma_symbol"] for row in table["spreads"]] == ["KO", "AAPL", "MSFT"]
    assert rows["KO"]["implied_ccl"] == pytest.approx(1450)
    assert rows["KO"]["gap_to_median"] == pytest.approx(1450 / 1500 - 1)
    assert rows["MSFT"]["implied_ccl"] == pytest.approx(24000 * 30 / 450)
    assert rows["AAPL"]["mep_gap"] == pytest.approx(10.5 * 20 / 200 - 1)
    assert rows["KO"]["mep_gap"] is None
    assert rows["AAPL"]["ars_turnover"] == 1_500_000


def test_spreads_on_a_given_day(client: TestClient) -> None:
    seed(client)
    table = client.get("/api/cedears/spreads", params={"day": "2026-12-03"}).json()
    assert [row["byma_symbol"] for row in table["spreads"]] == ["AAPL"]
    assert table["unpriced"] == 3


def test_spreads_without_data(client: TestClient) -> None:
    assert client.get("/api/cedears/spreads").json() == {
        "trade_date": None,
        "median_ccl": None,
        "spreads": [],
        "unpriced": 0,
    }


def test_compare_series(client: TestClient) -> None:
    seed(client)
    body = client.get("/api/cedears/compare/aapl", params={"days": 3650}).json()
    assert (body["us_symbol"], body["ratio"]) == ("AAPL", 20.0)
    series = {s["key"]: s for s in body["series"]}
    assert [p["trade_date"] for p in series["byma_ars"]["points"]] == [
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
    ]
    assert series["byma_usd"]["points"] == [{"trade_date": "2026-12-04", "value": 210.0}]
    assert series["byma_usd"]["currency"] == "USD"
    # Implied CCL only where both markets traded.
    assert [p["value"] for p in series["implied_ccl"]["points"]] == [1500.0, 1500.0]


def test_compare_without_ratio_has_only_the_raw_prices(client: TestClient) -> None:
    seed(client)
    keys = [s["key"] for s in client.get("/api/cedears/compare/NVDA").json()["series"]]
    assert keys == ["byma_ars", "nyse"]
    assert client.get("/api/cedears/compare/GGAL").status_code == 404
