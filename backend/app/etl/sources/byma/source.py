"""dlt source for BYMA Open Data: daily OHLCV candles and the instruments they come from.

The ``@dlt.source`` factory only wires things up; the logic lives in
``CandleSeriesLoader`` (one history series: chunked fetches, filtering and
warnings).
"""

import functools
import logging
import re
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import dlt
import pendulum
from dlt.extract.resource import DltResource
from pendulum import Date, DateTime
from pydantic import BaseModel, Field
from pydantic_extra_types.pendulum_dt import Date as DateField
from pydantic_extra_types.pendulum_dt import DateTime as DateTimeField
from pydantic_extra_types.pendulum_dt import Duration as DurationField

from app import logs
from app.etl.sources.byma import names as name_lookup
from app.etl.sources.byma.client import BymaApi, BymaAPIError, BymaClient
from app.etl.sources.byma.endpoints import HISTORY, INDEX_HISTORY, PANELS, Endpoint
from app.etl.sources.byma.models import CandleBatch, HistoryPayload
from app.etl.sources.byma.settlement import Settlement, Ticker
from app.market import BYMA, MarketClock, date_chunks, is_weekend

log = logging.getLogger(__name__)

# History older than ~2 years is not served (windows before it answer
# "no_data" or "error" with a blank errmsg). Verified live 2026-10-24.
MAX_HISTORY_DAYS = 730
INTRADAY_RESOLUTIONS = ("1", "5", "60")
RESOLUTIONS = (*INTRADAY_RESOLUTIONS, "D", "W", "M")

# New columns are fine; a column changing type means the API changed: fail loudly.
SCHEMA_CONTRACT: Any = {"columns": "evolve", "data_type": "freeze"}

CANDLE_KEY = ("symbol", "settlement", "resolution", "ts_utc")
INDEX_CANDLE_KEY = ("symbol", "resolution", "ts_utc")  # indices have no settlement
ZERO_STATE_KEY = "last_zero_bar_ts"  # Unix seconds, in each series' resource state
CANDLE_COLUMNS: Any = {
    "symbol": {"data_type": "text", "nullable": False},
    "settlement": {"data_type": "text"},
    "resolution": {"data_type": "text", "nullable": False},
    "ts_utc": {"data_type": "timestamp", "nullable": False},
    "trade_date": {"data_type": "date"},
    **{p: {"data_type": "double"} for p in ("open", "high", "low", "close")},
    "volume": {"data_type": "bigint"},
}


def first_load_start(
    market: MarketClock, start_date: str | None, backfill_days: int, max_history_days: int
) -> DateTime:
    """Where a series' first load begins, clamped to the history BYMA still serves."""
    today = market.today()
    start = market.day_start(start_date or today.subtract(days=backfill_days))
    oldest = market.day_start(today.subtract(days=max_history_days))
    if start < oldest:
        log.warning("start %s is beyond BYMA's history retention; using %s", start, oldest)
        return oldest
    return start


def format_days(days: Sequence[Date], limit: int = 5) -> str:
    """``2026-04-07, 2026-04-08 (+3 more)``"""
    shown = ", ".join(d.isoformat() for d in sorted(days)[:limit])
    return shown + (f" (+{len(days) - limit} more)" if len(days) > limit else "")


class SeriesSpec(BaseModel):
    """How to fetch one resolution: first-load start, chunk size, lookback."""

    resolution: str
    start: DateTimeField
    chunk_days: int
    lookback: DurationField
    market_open: Callable[[], bool]
    # Recovery run: reload [start, end) and leave the cursors where they are.
    recover_start: DateTimeField | None = None
    recover_end: DateTimeField | None = None

    def intraday(self) -> bool:
        return self.resolution in INTRADAY_RESOLUTIONS


class LoadReport(BaseModel):
    """What happened while loading one series; logs the warnings at the end."""

    label: str
    zero_warned_until: DateTimeField | None = None
    loaded: int = 0
    served_daily: bool = False
    zero_days: list[DateField] = Field(default_factory=list)
    weekend_days: list[DateField] = Field(default_factory=list)
    last_zero_at: DateTimeField | None = None

    def add(self, batch: CandleBatch) -> None:
        # Zero bars at or before ``zero_warned_until`` were reported by an earlier run.
        self.zero_days += batch.zero_days(after=self.zero_warned_until)
        self.weekend_days += batch.weekend_days()
        self.loaded += len(batch.useful())
        zeros = batch.zero_candles()
        if zeros:
            # Windows are fetched oldest first, so each batch's newest zero bar is the latest.
            self.last_zero_at = max(c.ts_utc for c in zeros)

    def log(self, since: DateTime) -> None:
        if self.served_daily:
            log.warning(
                "%s: BYMA served daily bars for an intraday resolution; skipped", self.label
            )
        if self.zero_days:
            weekends = sum(map(is_weekend, self.zero_days))
            log.warning(
                "%s: dropped %d all-zero bar(s) (no prices, no volume) on %s%s",
                self.label,
                len(self.zero_days),
                format_days(self.zero_days),
                f"; {weekends} on weekends" if weekends else "",
            )
        if self.weekend_days:
            log.warning(
                "%s: %d bar(s) with data dated on a weekend (kept, unexpected): %s",
                self.label,
                len(self.weekend_days),
                format_days(self.weekend_days),
            )
        log.info("%s: %d bar(s) from %s", self.label, self.loaded, since.date())


class CandleSeriesLoader:
    """Loads one (ticker, resolution) series from a history endpoint."""

    def __init__(
        self,
        client: BymaApi,
        endpoint: Endpoint,
        ticker: Ticker,
        spec: SeriesSpec,
        market: MarketClock = BYMA,
    ) -> None:
        self.client, self.endpoint, self.ticker, self.spec = client, endpoint, ticker, spec
        self.market = market

    def is_index(self) -> bool:
        return self.ticker.settlement is None

    def label(self) -> str:
        return f"{self.ticker.history_symbol()} {self.spec.resolution}"

    def resource_name(self) -> str:
        table = "index_candles" if self.is_index() else "candles"
        parts = (table, self.ticker.symbol, self.ticker.settlement or "", self.spec.resolution)
        return re.sub(r"[^0-9a-z]+", "_", "_".join(parts).lower()).strip("_")

    def is_done_for_today(self, loaded_until: DateTime | None) -> bool:
        """Intraday series already loaded today while the market is closed: nothing to do."""
        return (
            self.spec.intraday()
            and loaded_until is not None
            and self.market.trade_date(loaded_until) == self.market.today()
            and not self.spec.market_open()
        )

    def fetch(
        self, since: DateTime, report: LoadReport, until: DateTime | None = None
    ) -> Iterator[list[dict[str, Any]]]:
        """Yield row batches from ``since`` until ``until`` (default now), chunked; log
        ``report`` at the end."""
        end = until or self.market.now()
        for window_start, window_end in date_chunks(since, end, self.spec.chunk_days):
            params = {
                "symbol": self.ticker.history_symbol(),
                "resolution": self.spec.resolution,
                "from": window_start,
                "to": window_end,
            }
            log.debug("BYMA %s %s..%s", self.label(), window_start, window_end)
            try:
                raw = self.client.call(self.endpoint, params=params)
            except BymaAPIError as error:
                if not error.is_transient():
                    raise
                # The series keeps its own cursor, so the next run resumes where this stopped.
                log.warning(
                    "%s: BYMA answered HTTP %s after retries; series skipped until the next run",
                    self.label(),
                    error.status,
                    extra=logs.INCOMPLETE,
                )
                break
            payload = HistoryPayload.model_validate(raw)
            batch = payload.to_candles(self.ticker, self.spec.resolution, self.market)
            if self.spec.intraday() and batch.is_daily(self.market):
                # Observed live (2026-10): the free endpoint answers intraday
                # resolutions with daily bars. Don't store them mislabelled.
                report.served_daily = True
                continue
            report.add(batch)
            if batch.useful():
                yield [c.row() for c in batch.useful()]
        report.log(since)

    def resource(self) -> DltResource:
        """A merge resource with its own incremental cursor and lookback lag."""
        columns = (
            {k: v for k, v in CANDLE_COLUMNS.items() if k != "settlement"}
            if self.is_index()
            else CANDLE_COLUMNS
        )

        @dlt.resource(
            name=self.resource_name(),
            table_name="index_candles" if self.is_index() else "candles",
            write_disposition="merge",
            primary_key=INDEX_CANDLE_KEY if self.is_index() else CANDLE_KEY,
            columns=columns,
            schema_contract=SCHEMA_CONTRACT,
            parallelized=True,
        )
        def series(
            cursor: dlt.sources.incremental[DateTime] = dlt.sources.incremental(
                "ts_utc", initial_value=self.spec.start, lag=self.spec.lookback.total_seconds()
            ),
        ) -> Iterator[list[dict[str, Any]]]:
            if self.spec.recover_start is not None:
                # A bounded incremental keeps no state: the cursors stay untouched.
                report = LoadReport(label=self.label())
                yield from self.fetch(self.spec.recover_start, report, self.spec.recover_end)
                return
            stored = cursor.get_state().get("last_value")
            loaded_until = pendulum.instance(stored) if stored is not None else None
            if self.is_done_for_today(loaded_until):
                log.info("Skipping %s: market closed and today already loaded", self.label())
                return
            # last_value already has the lookback lag applied (re-fetches late corrections).
            since = pendulum.instance(cursor.last_value) if cursor.last_value else self.spec.start
            # Dropped all-zero bars never move the cursor, so a series whose newest bars
            # are all zero would be re-fetched (and warned about) from the cursor on every
            # run. The newest one seen is kept in the resource state and starts the next fetch.
            state = dlt.current.resource_state()
            stored_zero = state.get(ZERO_STATE_KEY)
            warned_until = pendulum.from_timestamp(stored_zero) if stored_zero else None
            if warned_until is not None:
                since = max(since, warned_until - self.spec.lookback)
            report = LoadReport(label=self.label(), zero_warned_until=warned_until)
            yield from self.fetch(since, report)
            if report.last_zero_at is not None and (
                warned_until is None or report.last_zero_at > warned_until
            ):
                state[ZERO_STATE_KEY] = int(report.last_zero_at.timestamp())

        if self.spec.recover_start is not None:
            return series(
                cursor=dlt.sources.incremental(
                    "ts_utc",
                    initial_value=self.spec.recover_start,
                    end_value=self.spec.recover_end or self.market.now(),
                )
            )
        return series


@dlt.source(name="byma_candles")
def byma_candles_source(
    symbols: Sequence[str] = (),
    settlement: str = "24HS",
    resolutions: Sequence[str] = ("D",),
    backfill_days: int = 14,
    start_date: str | None = None,
    include_indices: Sequence[str] = (),
    panels: Sequence[str] = ("leading-equity",),
    chunk_days_daily: int = 365,
    chunk_days_intraday: int = 5,
    lookback_days_daily: float = 3,
    lookback_days_intraday: float = 1,
    delay: float = 0.2,
    timeout: float = 20,
    workers: int = 4,
    retry_attempts: int = 5,
    max_history_days: int = MAX_HISTORY_DAYS,
    recover_from: str | None = None,
    recover_to: str | None = None,
    market: MarketClock = BYMA,
    names: bool = True,
) -> list[DltResource]:
    """OHLCV candles per (symbol, settlement, resolution) into ``candles``.

    The first load of a series starts ``backfill_days`` ago (or at
    ``start_date`` when given); later loads are incremental.

    ``symbols`` empty means every ticker listed in ``panels`` for ``settlement``.
    ``include_indices`` (e.g. ``["M"]`` for S&P Merval) loads ``index_candles``.
    ``instruments`` is refreshed from ``panels`` on every run (all settlements).
    ``recover_from`` / ``recover_to`` (market dates, inclusive) make a recovery
    run: that range is fetched again and merged, and the cursors don't move.
    ``market`` is the clock (tests pass one with a fixed "today").
    ``names`` fills ``instrument_names`` (company names for search): one BYMA
    call per ticker the first time it is listed, none afterwards.
    """
    for r in resolutions:
        if r not in RESOLUTIONS:
            raise ValueError(f"Unknown resolution {r!r}. Use one of {RESOLUTIONS}.")
    unknown = set(panels) - set(PANELS)
    if unknown:
        raise ValueError(f"Unknown panels {sorted(unknown)}. Available: {sorted(PANELS)}")
    window = Settlement.parse(settlement)
    client = BymaClient(
        timeout=timeout, delay=delay, max_concurrency=workers, max_attempts=retry_attempts
    )
    tickers = [Ticker.of(s, window) for s in symbols if s.strip()] or client.tickers_in(
        panels, window
    )
    start = first_load_start(market, start_date, backfill_days, max_history_days)
    market_open = functools.cache(client.market_open)
    recover_start = market.day_start(recover_from) if recover_from else None
    recover_end = (
        market.day_start(pendulum.Date.fromisoformat(recover_to).add(days=1))
        if recover_from and recover_to
        else None
    )

    def spec(resolution: str) -> SeriesSpec:
        intraday = resolution in INTRADAY_RESOLUTIONS
        return SeriesSpec(
            resolution=resolution,
            start=start,
            chunk_days=chunk_days_intraday if intraday else chunk_days_daily,
            lookback=pendulum.duration(
                days=lookback_days_intraday if intraday else lookback_days_daily
            ),
            market_open=market_open,
            recover_start=recover_start,
            recover_end=recover_end,
        )

    seen_at = market.now().in_tz("UTC")

    @dlt.resource(
        write_disposition="merge",
        primary_key=("symbol", "settlement"),
        schema_contract=SCHEMA_CONTRACT,
    )
    def instruments() -> Iterator[list[dict[str, Any]]]:
        for name in panels:
            yield [row.instrument(name, seen_at).row() for row in client.panel(name)]

    series = [(HISTORY, t) for t in dict.fromkeys(tickers)]
    series += [(INDEX_HISTORY, Ticker.of(i)) for i in dict.fromkeys(include_indices)]
    extras = [name_lookup.NameLoader(client, panels, workers).resource()] if names else []
    return [
        instruments,
        *extras,
        *(
            CandleSeriesLoader(client, endpoint, ticker, spec(r), market).resource()
            for endpoint, ticker in series
            for r in resolutions
        ),
    ]
