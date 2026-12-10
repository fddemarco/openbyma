from collections.abc import Callable

import fastapi
import pytest
from fastapi.testclient import TestClient

from app import cedears, warehouse
from app.admin_api.routers import cedears as cedears_router
from app.etl.sources import byma

PROFILES = {
    "BRKB": {"simboloMercado": "BRK/B", "denominacion": "BERKSHIRE", "mercadoOrigen": "NYSE"},
    "ZZZZ": {"simboloMercado": "ZZ", "denominacion": "ZED CORP", "mercadoOrigen": "NASDAQ"},
}


def lookup(profiles: dict[str, dict[str, str]]) -> Callable[[str], byma.SecurityProfile | None]:
    def profile(symbol: str) -> byma.SecurityProfile | None:
        raw = profiles.get(symbol)
        if raw is not None and "error" in raw:
            raise RuntimeError(raw["error"])
        return byma.SecurityProfile.model_validate(raw) if raw else None

    return profile


@pytest.fixture(autouse=True)
def no_byma_profiles(client: TestClient) -> None:
    """Sync never calls the live BYMA API in tests; a test can install its own lookup."""
    use_profiles(client, None)


def use_profiles(client: TestClient, profiles: dict[str, dict[str, str]] | None) -> None:
    app = client.app
    assert isinstance(app, fastapi.FastAPI)
    resolved = lookup(profiles) if profiles is not None else None
    app.dependency_overrides[cedears_router.get_profiles] = lambda: resolved


def seed_byma() -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute(
            "CREATE TABLE byma.instruments (symbol TEXT, settlement TEXT, panel TEXT, "
            "currency TEXT)"
        )
        duck_cursor.execute(
            """
            INSERT INTO byma.instruments VALUES
              ('AAPL', '24HS', 'cedears', 'ARS'),
              ('AAPLB', '24HS', 'cedears', 'ARS'),
              ('AAPLD', '24HS', 'cedears', 'USD'),
              ('AAPLC', '24HS', 'cedears', 'EXT'),
              ('BRKB', '24HS', 'cedears', 'ARS'),
              ('ZZZZ', '24HS', 'cedears', 'ARS'),
              ('GGAL', '24HS', 'leading-equity', 'ARS')
            """
        )
        duck_cursor.execute(
            "CREATE TABLE byma.candles (symbol TEXT, settlement TEXT, resolution TEXT, "
            "trade_date DATE, close DOUBLE, volume BIGINT)"
        )
        # AAPLD trades at 1/20 of the US price; one stale print is an outlier.
        duck_cursor.execute(
            """
            INSERT INTO byma.candles VALUES
              ('AAPLD', '24HS', 'D', '2026-10-20', 10.0, 100),
              ('AAPLD', '24HS', 'D', '2026-10-21', 10.1, 100),
              ('AAPLD', '24HS', 'D', '2026-10-22', 2.0, 100),
              ('AAPLD', '24HS', 'D', '2026-10-23', 10.0, 0)
            """
        )


def seed_yahoo() -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA yahoo")
        duck_cursor.execute("CREATE TABLE yahoo.instruments (symbol TEXT)")
        duck_cursor.execute("INSERT INTO yahoo.instruments VALUES ('AAPL'), ('BRK-B')")
        duck_cursor.execute(
            "CREATE TABLE yahoo.candles (symbol TEXT, trade_date DATE, close DOUBLE)"
        )
        duck_cursor.execute(
            """
            INSERT INTO yahoo.candles VALUES
              ('AAPL', '2026-10-20', 201.0),
              ('AAPL', '2026-10-21', 202.0),
              ('AAPL', '2026-10-22', 199.0),
              ('AAPL', '2026-10-23', 200.0)
            """
        )


def test_sync_maps_listed_cedears_and_estimates_ratios(client: TestClient) -> None:
    seed_byma()
    seed_yahoo()
    report = client.post("/api/cedears/mapping/sync").json()
    assert report == {
        "added": ["AAPL", "BRKB", "ZZZZ"],
        "updated": [],
        "kept_manual": [],
        "not_on_yahoo": ["ZZZZ"],
    }
    rows = {row["byma_symbol"]: row for row in client.get("/api/cedears/mapping").json()}
    assert rows["BRKB"]["us_symbol"] == "BRK-B"
    assert rows["AAPL"]["ratio"] == 20.0
    assert rows["AAPL"]["ratio_estimated"] is True
    assert rows["BRKB"]["ratio"] is None
    assert rows["AAPL"]["origin"] == "auto"


def test_ratios_prefer_the_cable_line_and_correct_mep_for_the_gap(client: TestClient) -> None:
    with warehouse.cursor() as duck_cursor:
        duck_cursor.execute("CREATE SCHEMA byma")
        duck_cursor.execute(
            "CREATE TABLE byma.instruments (symbol TEXT, settlement TEXT, panel TEXT, "
            "currency TEXT)"
        )
        duck_cursor.execute(
            "INSERT INTO byma.instruments VALUES ('AAPL', '24HS', 'cedears', 'ARS'), "
            "('KO', '24HS', 'cedears', 'ARS')"
        )
        duck_cursor.execute(
            "CREATE TABLE byma.candles (symbol TEXT, resolution TEXT, trade_date DATE, "
            "close DOUBLE, volume BIGINT)"
        )
        duck_cursor.execute("CREATE SCHEMA yahoo")
        duck_cursor.execute("CREATE TABLE yahoo.instruments (symbol TEXT)")
        duck_cursor.execute(
            "CREATE TABLE yahoo.candles (symbol TEXT, trade_date DATE, close DOUBLE)"
        )
        # The MEP line (D) trades 6 % above par: US / D = ratio / 1.06.
        for day in ("2026-11-02", "2026-11-03", "2026-11-04"):
            duck_cursor.execute(
                f"""
                INSERT INTO byma.candles VALUES
                  ('AAPLC', 'D', '{day}', 10.0, 5), ('AAPLD', 'D', '{day}', 10.6, 5),
                  ('KOD', 'D', '{day}', 10.6, 5);
                INSERT INTO yahoo.candles VALUES ('AAPL', '{day}', 200.0), ('KO', '{day}', 100.0)
                """
            )
    client.post("/api/cedears/mapping/sync")
    rows = {row["byma_symbol"]: row["ratio"] for row in client.get("/api/cedears/mapping").json()}
    # D alone would round 200 / 10.6 = 18.9 to 19 and 100 / 10.6 = 9.4 to 9.
    assert rows == {"AAPL": 20.0, "KO": 10.0}


def test_sync_without_yahoo_data_maps_without_ratios(client: TestClient) -> None:
    seed_byma()
    report = client.post("/api/cedears/mapping/sync").json()
    assert report["added"] == ["AAPL", "BRKB", "ZZZZ"]
    assert report["not_on_yahoo"] == []
    assert all(row["ratio"] is None for row in client.get("/api/cedears/mapping").json())


def test_manual_edits_survive_a_sync(client: TestClient) -> None:
    seed_byma()
    client.post("/api/cedears/mapping/sync")
    edited = client.put(
        "/api/cedears/mapping/zzzz",
        json={"us_symbol": " zz ", "ratio": 4, "ratio_estimated": False},
    ).json()
    assert (edited["byma_symbol"], edited["us_symbol"], edited["origin"]) == (
        "ZZZZ",
        "ZZ",
        "manual",
    )
    report = client.post("/api/cedears/mapping/sync").json()
    assert report["kept_manual"] == ["ZZZZ"]
    rows = {row["byma_symbol"]: row for row in client.get("/api/cedears/mapping").json()}
    assert (rows["ZZZZ"]["us_symbol"], rows["ZZZZ"]["ratio"]) == ("ZZ", 4.0)


def test_delete_mapping(client: TestClient) -> None:
    seed_byma()
    client.post("/api/cedears/mapping/sync")
    assert client.delete("/api/cedears/mapping/AAPL").status_code == 204
    assert client.delete("/api/cedears/mapping/AAPL").status_code == 404
    assert [row["byma_symbol"] for row in client.get("/api/cedears/mapping").json()] == [
        "BRKB",
        "ZZZZ",
    ]


def test_sync_with_an_empty_warehouse_does_nothing(client: TestClient) -> None:
    assert client.post("/api/cedears/mapping/sync").json()["added"] == []


def test_sync_takes_the_us_ticker_from_byma_profiles(client: TestClient) -> None:
    seed_byma()
    seed_yahoo()
    use_profiles(client, PROFILES)
    report = client.post("/api/cedears/mapping/sync").json()
    assert report["not_on_yahoo"] == ["ZZZZ"]  # ZZ is not in the Yahoo universe
    rows = {row["byma_symbol"]: row for row in client.get("/api/cedears/mapping").json()}
    assert (rows["BRKB"]["us_symbol"], rows["BRKB"]["name"]) == ("BRK-B", "BERKSHIRE")
    assert (rows["ZZZZ"]["us_symbol"], rows["ZZZZ"]["exchange"]) == ("ZZ", "NASDAQ")
    # No profile: the guess stays.
    assert (rows["AAPL"]["us_symbol"], rows["AAPL"]["name"]) == ("AAPL", None)


def test_profiled_rows_are_not_looked_up_again(client: TestClient) -> None:
    seed_byma()
    use_profiles(client, PROFILES)
    client.post("/api/cedears/mapping/sync")
    use_profiles(client, {"ZZZZ": {"simboloMercado": "OTHER"}})
    assert client.post("/api/cedears/mapping/sync").json()["updated"] == []
    rows = {row["byma_symbol"]: row for row in client.get("/api/cedears/mapping").json()}
    assert rows["ZZZZ"]["us_symbol"] == "ZZ"


def test_a_failing_profile_falls_back_to_the_guess(client: TestClient) -> None:
    seed_byma()
    use_profiles(client, {"BRKB": {"error": "HTTP 503"}})
    assert client.post("/api/cedears/mapping/sync").status_code == 200
    rows = {row["byma_symbol"]: row for row in client.get("/api/cedears/mapping").json()}
    assert (rows["BRKB"]["us_symbol"], rows["BRKB"]["name"]) == ("BRK-B", None)


def test_guess_and_round() -> None:
    assert cedears.guess_us_symbol("BRKB") == "BRK-B"
    assert cedears.guess_us_symbol("KO") == "KO"
    assert cedears.yahoo_symbol("brk/b") == "BRK-B"
    assert cedears.round_ratio(19.6) == 20.0
    assert cedears.round_ratio(0.333) == 0.33
