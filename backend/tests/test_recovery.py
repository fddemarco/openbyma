from collections.abc import Iterator
from typing import Any

import pendulum
import pytest
import responses
from fastapi.testclient import TestClient

from app import market
from app.etl.sources import yahoo
from tests.byma_fixtures import FakeByma
from tests.yahoo_fixtures import FakeYahoo


@pytest.fixture
def api_mock() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def create(client: TestClient, source: str, params: dict[str, Any]) -> int:
    response = client.post(
        "/api/pipelines",
        json={"name": source, "source": source, "dataset": "byma", "params": params},
    )
    return response.json()["id"]


def as_day(timestamp: str) -> pendulum.Date:
    return market.BYMA.trade_date(pendulum.from_timestamp(int(timestamp)))


def test_byma_recovery_reloads_the_range_and_keeps_the_cursor(
    client: TestClient, api_mock: responses.RequestsMock
) -> None:
    fake = FakeByma(api_mock)
    params = {"symbols": ["GGAL"], "start_date": "2026-09-01", "delay": 0}
    pipeline_id = create(client, "byma_candles", params)
    first = client.post(f"/api/pipelines/{pipeline_id}/run").json()
    assert client.get(f"/api/runs/{first['id']}").json()["status"] == "success"

    fake.history_calls.clear()
    response = client.post(
        f"/api/pipelines/{pipeline_id}/recover", json={"start": "2026-09-16", "end": "2026-09-17"}
    )
    assert response.status_code == 202
    run = client.get(f"/api/runs/{response.json()['id']}").json()
    assert run["status"] == "success"
    assert (run["recover_from"], run["recover_to"]) == ("2026-09-16", "2026-09-17")
    assert run["rows_loaded"] >= 2  # two bars (plus instruments)
    windows = [(as_day(c["from"]), as_day(c["to"])) for c in fake.history_calls]
    assert windows == [(pendulum.date(2026, 9, 16), pendulum.date(2026, 9, 18))]

    # The cursor did not move back: the next regular run starts near the newest bar.
    fake.history_calls.clear()
    client.post(f"/api/pipelines/{pipeline_id}/run")
    assert as_day(fake.history_calls[0]["from"]) >= pendulum.date(2026, 9, 18)


def test_recovery_needs_a_recoverable_source_and_a_valid_range(client: TestClient) -> None:
    example = create(client, "example", {})
    assert (
        client.post(f"/api/pipelines/{example}/recover", json={"start": "2026-09-01"}).status_code
        == 422
    )
    candles = create(client, "byma_candles", {})
    backwards = {"start": "2026-09-10", "end": "2026-09-01"}
    assert client.post(f"/api/pipelines/{candles}/recover", json=backwards).status_code == 422


def test_yahoo_recovery_loads_the_range_without_moving_cursors() -> None:
    fake = FakeYahoo()
    clock = market.MarketCalendar(
        market.NEW_YORK, clock=lambda: pendulum.datetime(2026, 10, 23, 22)
    )
    loader = yahoo.CandleLoader(
        fake, clock, yahoo.Budget(5), years=1, lookback_days=5, batch_size=10
    )
    state = {"AAPL": "2026-10-23"}
    recover = (pendulum.date(2026, 10, 5), pendulum.date(2026, 10, 9))
    batches = list(loader.load(["AAPL", "MSFT"], state, recover))
    days = {row["trade_date"] for batch in batches for row in batch}
    assert days == {pendulum.date(2026, 10, d) for d in range(5, 10)}
    assert fake.history_calls == [(pendulum.date(2026, 10, 5), ["AAPL", "MSFT"])]
    assert state == {"AAPL": "2026-10-23"}
