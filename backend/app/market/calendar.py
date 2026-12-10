"""Market dates: trading days and instants seen from the market's timezone."""

import datetime
from collections.abc import Callable, Iterator
from typing import Protocol

import holidays
import pendulum

BUENOS_AIRES = "America/Argentina/Buenos_Aires"
NEW_YORK = "America/New_York"


class MarketClock(Protocol):
    """What consumers need from a market calendar."""

    timezone: pendulum.Timezone

    def now(self) -> pendulum.DateTime: ...

    def today(self) -> pendulum.Date: ...

    def trade_date(self, instant: pendulum.DateTime) -> pendulum.Date: ...

    def day_start(self, day: pendulum.Date | str) -> pendulum.DateTime: ...

    def is_midnight(self, instant: pendulum.DateTime) -> bool: ...

    def market_date_of(self, instant: datetime.datetime) -> pendulum.Date: ...

    def holiday(self, day: pendulum.Date) -> str | None: ...

    def is_trading_day(self, day: pendulum.Date) -> bool: ...


def is_weekend(day: pendulum.Date) -> bool:
    return day.day_of_week in (pendulum.SATURDAY, pendulum.SUNDAY)


def as_date(value: datetime.date) -> pendulum.Date:
    """A stdlib ``date`` (from DuckDB or FastAPI) as a pendulum ``Date``."""
    if isinstance(value, pendulum.Date):
        return value
    return pendulum.date(value.year, value.month, value.day)


def date_chunks(
    start: pendulum.DateTime, end: pendulum.DateTime, days: int
) -> Iterator[tuple[int, int]]:
    """Split ``[start, end]`` into consecutive ``(from, to)`` Unix-second windows."""
    cursor = start
    while cursor < end:
        upper = min(cursor.add(days=days), end)
        yield int(cursor.timestamp()), int(upper.timestamp())
        cursor = upper


class MarketCalendar:
    """``MarketClock`` for one timezone, with an injectable clock."""

    def __init__(
        self,
        timezone: str = BUENOS_AIRES,
        clock: Callable[[], pendulum.DateTime] | None = None,
        closed_days: holidays.HolidayBase | None = None,
    ) -> None:
        self.timezone = pendulum.timezone(timezone)
        self._clock = clock or utc_now
        # Days the exchange is closed besides weekends (generated per year on first use).
        self.closed_days = closed_days

    def now(self) -> pendulum.DateTime:
        return self._clock().in_tz(self.timezone)

    def today(self) -> pendulum.Date:
        return self.now().date()

    def trade_date(self, instant: pendulum.DateTime) -> pendulum.Date:
        return instant.in_tz(self.timezone).date()

    def day_start(self, day: pendulum.Date | str) -> pendulum.DateTime:
        """Midnight of a market date, in UTC."""
        market_day = pendulum.Date.fromisoformat(day) if isinstance(day, str) else day
        midnight = pendulum.datetime(
            market_day.year, market_day.month, market_day.day, tz=self.timezone
        )
        return midnight.in_tz("UTC")

    def is_midnight(self, instant: pendulum.DateTime) -> bool:
        return instant.in_tz(self.timezone).time() == pendulum.time(0)

    def market_date_of(self, instant: datetime.datetime) -> pendulum.Date:
        """Market date of a stdlib ``datetime``; naive values are UTC (SQLite stores UTC)."""
        return self.trade_date(pendulum.instance(instant, tz="UTC"))

    def holiday(self, day: pendulum.Date) -> str | None:
        """Name of the holiday that closes the market on ``day``, if any."""
        if self.closed_days is None:
            return None
        return self.closed_days.get(datetime.date(day.year, day.month, day.day))

    def is_trading_day(self, day: pendulum.Date) -> bool:
        return not is_weekend(day) and self.holiday(day) is None


def utc_now() -> pendulum.DateTime:
    return pendulum.now("UTC")


# BYMA closes on Argentina's national holidays; bridge days decreed late may be missing.
BYMA = MarketCalendar(closed_days=holidays.country_holidays("AR"))
NYSE = MarketCalendar(NEW_YORK, closed_days=holidays.financial_holidays("NYSE"))
