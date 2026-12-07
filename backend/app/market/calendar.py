"""Market dates: trading days and instants seen from the market's timezone."""

from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Protocol

import pendulum
from pendulum import Date, DateTime, Timezone

BUENOS_AIRES = "America/Argentina/Buenos_Aires"
NEW_YORK = "America/New_York"


class MarketClock(Protocol):
    """What consumers need from a market calendar."""

    timezone: Timezone

    def now(self) -> DateTime: ...

    def today(self) -> Date: ...

    def trade_date(self, instant: DateTime) -> Date: ...

    def day_start(self, day: Date | str) -> DateTime: ...

    def is_midnight(self, instant: DateTime) -> bool: ...

    def market_date_of(self, instant: datetime) -> Date: ...


def is_weekend(day: Date) -> bool:
    return day.day_of_week in (pendulum.SATURDAY, pendulum.SUNDAY)


def as_date(value: date) -> Date:
    """A stdlib ``date`` (from DuckDB or FastAPI) as a pendulum ``Date``."""
    if isinstance(value, Date):
        return value
    return pendulum.date(value.year, value.month, value.day)


def date_chunks(start: DateTime, end: DateTime, days: int) -> Iterator[tuple[int, int]]:
    """Split ``[start, end]`` into consecutive ``(from, to)`` Unix-second windows."""
    cursor = start
    while cursor < end:
        upper = min(cursor.add(days=days), end)
        yield int(cursor.timestamp()), int(upper.timestamp())
        cursor = upper


class MarketCalendar:
    """``MarketClock`` for one timezone, with an injectable clock."""

    def __init__(
        self, timezone: str = BUENOS_AIRES, clock: Callable[[], DateTime] | None = None
    ) -> None:
        self.timezone = pendulum.timezone(timezone)
        self._clock = clock or utc_now

    def now(self) -> DateTime:
        return self._clock().in_tz(self.timezone)

    def today(self) -> Date:
        return self.now().date()

    def trade_date(self, instant: DateTime) -> Date:
        return instant.in_tz(self.timezone).date()

    def day_start(self, day: Date | str) -> DateTime:
        """Midnight of a market date, in UTC."""
        market_day = Date.fromisoformat(day) if isinstance(day, str) else day
        midnight = pendulum.datetime(
            market_day.year, market_day.month, market_day.day, tz=self.timezone
        )
        return midnight.in_tz("UTC")

    def is_midnight(self, instant: DateTime) -> bool:
        return instant.in_tz(self.timezone).time() == pendulum.time(0)

    def market_date_of(self, instant: datetime) -> Date:
        """Market date of a stdlib ``datetime``; naive values are UTC (SQLite stores UTC)."""
        return self.trade_date(pendulum.instance(instant, tz="UTC"))


def utc_now() -> DateTime:
    return pendulum.now("UTC")


BYMA = MarketCalendar()
NYSE = MarketCalendar(NEW_YORK)
