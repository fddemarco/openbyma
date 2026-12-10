"""An offline source for tests that need a cheap pipeline (registered as ``example`` by
``conftest.py``)."""

import random
from collections.abc import Iterator
from typing import Any

import dlt
import pendulum


@dlt.source(name="example")
def example_source(rows: int = 100, seed: int = 42) -> Any:
    @dlt.resource(name="orders", primary_key="id", write_disposition="merge")
    def orders() -> Iterator[dict[str, Any]]:
        randomizer = random.Random(seed)
        start = pendulum.datetime(2024, 1, 1)
        for i in range(1, rows + 1):
            yield {
                "id": i,
                "customer": f"customer_{randomizer.randint(1, 20)}",
                "amount": round(randomizer.uniform(5, 500), 2),
                "ordered_at": start.add(hours=i),
            }

    return orders
