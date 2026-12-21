"""Runs the daily chain once per BYMA trading day, at the configured time or at the first
check after it (an API started at 20:00 still loads that day). A thread in the API checks
every minute; nothing runs when ``DAILY_RUN_AT`` is empty."""

import logging
import threading
from collections.abc import Callable
from typing import Protocol

import pendulum
import sqlmodel

from app import db, market, models
from app.schedule import chain

log = logging.getLogger(__name__)

LOOKAHEAD_DAYS = 15
POLL_SECONDS = 60.0


def parse_time(text: str | None) -> pendulum.Time | None:
    if not text:
        return None
    hours, _, minutes = text.partition(":")
    return pendulum.time(int(hours), int(minutes))


def ran_on(
    new_session: Callable[[], sqlmodel.Session], clock: market.MarketClock
) -> Callable[[pendulum.Date], bool]:
    """Whether the chain already started on a market date: a scheduled candles run that
    day. Survives API restarts, so a reload doesn't run the chain twice."""

    def check(day: pendulum.Date) -> bool:
        with new_session() as session:
            pipeline = db.pipeline_by_name(session, chain.CANDLES)
            if pipeline is None:
                return False
            runs = session.exec(
                sqlmodel.select(models.Run)
                .where(models.Run.pipeline_id == pipeline.id)
                .where(models.Run.trigger == models.RunTrigger.schedule)
                .order_by(sqlmodel.desc(models.Run.started_at))
                .limit(5)
            ).all()
            return any(clock.market_date_of(run.started_at) == day for run in runs)

    return check


class Chain(Protocol):
    def run(self) -> chain.ChainResult: ...


class DailyScheduler:
    def __init__(
        self,
        daily: Chain,
        run_at: pendulum.Time | None,
        already_ran: Callable[[pendulum.Date], bool],
        clock: market.MarketClock = market.BYMA,
        poll_seconds: float = POLL_SECONDS,
    ) -> None:
        self.daily = daily
        self.run_at = run_at
        self.already_ran = already_ran
        self.clock = clock
        self.poll_seconds = poll_seconds
        self.last: chain.ChainResult | None = None
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread: threading.Thread | None = None

    def running(self) -> bool:
        return self.lock.locked()

    def due(self) -> bool:
        if self.run_at is None:
            return False
        now = self.clock.now()
        today = now.date()
        return (
            self.clock.is_trading_day(today)
            and now.time() >= self.run_at
            and not (self.last is not None and self.last.market_date == today)
            and not self.already_ran(today)
        )

    def next_run(self) -> pendulum.DateTime | None:
        """When the chain runs next: later today, or on the next trading day."""
        if self.run_at is None:
            return None
        now = self.clock.now()
        today = now.date()
        for offset in range(LOOKAHEAD_DAYS):
            day = today.add(days=offset)
            if not self.clock.is_trading_day(day):
                continue
            if offset == 0 and (
                (self.last is not None and self.last.market_date == today)
                or self.already_ran(today)
            ):
                continue
            moment = pendulum.datetime(
                day.year, day.month, day.day, self.run_at.hour, self.run_at.minute, tz=now.tz
            )
            return max(moment, now) if offset == 0 else moment
        return None

    def run_now(self) -> chain.ChainResult | None:
        """Run the chain unless it is running already (then None)."""
        if not self.lock.acquire(blocking=False):
            return None
        try:
            self.last = self.daily.run()
            return self.last
        finally:
            self.lock.release()

    def tick(self) -> chain.ChainResult | None:
        return self.run_now() if self.due() else None

    def loop(self) -> None:
        while not self.stopping.wait(self.poll_seconds):
            try:
                self.tick()
            except Exception:
                log.exception("Daily chain: the scheduled check failed")

    def start(self) -> None:
        if self.run_at is None or self.thread is not None:
            return
        log.info("Daily chain scheduled at %s on BYMA trading days", self.run_at)
        self.thread = threading.Thread(target=self.loop, name="daily-chain", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
