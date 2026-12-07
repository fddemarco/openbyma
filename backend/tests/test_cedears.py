from fastapi.testclient import TestClient

from app import cedears, warehouse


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


def test_guess_and_round() -> None:
    assert cedears.guess_us_symbol("BRKB") == "BRK-B"
    assert cedears.guess_us_symbol("KO") == "KO"
    assert cedears.round_ratio(19.6) == 20.0
    assert cedears.round_ratio(0.333) == 0.33
