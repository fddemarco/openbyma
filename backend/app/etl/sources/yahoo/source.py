"""dlt source for Yahoo Finance: daily candles, fundamentals and earnings of a US universe.

The universe is the ``top`` US stocks by traded value, a list of ETFs, the
underlyings of the mapped CEDEARs and any extra ``symbols``. Fundamentals are
also read for the local stocks BYMA lists, under their Buenos Aires ticker
(``GGAL.BA``), so they can be compared; their prices come from BYMA, not Yahoo. A run stops at
``budget_minutes``; whatever is left is logged as incomplete (the run is then
``partial``) and the next run resumes, since every ticker keeps its own cursor.
"""

import itertools
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import dlt
import pendulum
import sqlmodel

from app import cedears, db, holdings, logs, market, warehouse
from app import models as app_models
from app.etl.sources.yahoo import client, models, universe

log = logging.getLogger(__name__)

# New columns are fine; a column changing type means the API changed: fail loudly.
SCHEMA_CONTRACT: Any = {"columns": "evolve", "data_type": "freeze"}

LOADED_UNTIL = "loaded_until"  # resource state: {symbol: ISO date of the newest bar}
FETCHED_ON = "fetched_on"  # resource state: {symbol: ISO date of the last snapshot}


class Budget:
    """A deadline shared by all resources of one run."""

    def __init__(self, minutes: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.deadline = clock() + minutes * 60

    def exhausted(self) -> bool:
        return self.clock() >= self.deadline


def sample(symbols: Sequence[str], limit: int = 10) -> str:
    """``AAPL, MSFT (+3 more)``"""
    shown = ", ".join(sorted(symbols)[:limit])
    return shown + (f" (+{len(symbols) - limit} more)" if len(symbols) > limit else "")


def report_incomplete(what: str, symbols: Sequence[str], reason: str) -> None:
    if symbols:
        log.warning(
            "Yahoo %s: %d ticker(s) not loaded (%s): %s",
            what,
            len(symbols),
            reason,
            sample(symbols),
            extra=logs.INCOMPLETE,
        )


class CandleLoader:
    """Daily bars for many tickers, in batches, each ticker resuming from its own cursor."""

    def __init__(
        self,
        api: client.YahooApi,
        clock: market.MarketClock,
        budget: Budget,
        years: int,
        lookback_days: int,
        batch_size: int,
    ) -> None:
        self.api, self.clock, self.budget = api, clock, budget
        self.years, self.lookback_days, self.batch_size = years, lookback_days, batch_size

    def start_for(self, loaded_until: str | None) -> pendulum.Date:
        """First day to fetch: ``years`` back on a first load, else a short lookback
        that re-reads late corrections."""
        oldest = self.clock.today().subtract(years=self.years)
        if loaded_until is None:
            return oldest
        return max(
            oldest, pendulum.Date.fromisoformat(loaded_until).subtract(days=self.lookback_days)
        )

    def batches(
        self, symbols: Sequence[str], state: dict[str, str]
    ) -> list[tuple[pendulum.Date, list[str]]]:
        """Tickers grouped by start date (oldest first), split into download batches."""
        by_start: dict[pendulum.Date, list[str]] = {}
        for symbol in symbols:
            by_start.setdefault(self.start_for(state.get(symbol)), []).append(symbol)
        return [
            (start, list(batch))
            for start in sorted(by_start)
            for batch in itertools.batched(by_start[start], self.batch_size)
        ]

    def load(
        self,
        symbols: Sequence[str],
        state: dict[str, str],
        recover: tuple[pendulum.Date, pendulum.Date] | None = None,
    ) -> Iterator[list[dict[str, Any]]]:
        """Load and move each ticker's cursor; with ``recover`` (inclusive dates), reload
        that range for every ticker and leave the cursors alone."""
        missing: list[str] = []
        failed: list[str] = []
        skipped: list[str] = []
        batches = (
            [(recover[0], list(b)) for b in itertools.batched(symbols, self.batch_size)]
            if recover
            else self.batches(symbols, state)
        )
        for start, batch in batches:
            if self.budget.exhausted():
                skipped += batch
                continue
            log.info("Yahoo candles: %d ticker(s) from %s", len(batch), start)
            try:
                bars = self.api.history(batch, start, recover[1] if recover else None)
            except Exception as error:
                log.info("Yahoo candles: batch from %s failed: %s", start, error)
                failed += batch
                continue
            rows: list[dict[str, Any]] = []
            for symbol in batch:
                candles = bars.get(symbol) or []
                if not candles:
                    missing.append(symbol)
                    continue
                rows += [candle.row() for candle in candles]
                if recover is None:
                    state[symbol] = max(candle.trade_date for candle in candles).isoformat()
            if rows:
                yield rows
        report_incomplete("candles", missing, "no data returned")
        report_incomplete("candles", failed, "request failed")
        report_incomplete("candles", skipped, "time budget used up; the next run continues")


class SnapshotLoader:
    """Per-ticker calls (fundamentals, earnings) refreshed at most every ``max_age_days``."""

    def __init__(
        self,
        what: str,
        fetch: Callable[[str], list[models.YahooRow]],
        clock: market.MarketClock,
        budget: Budget,
        max_age_days: int,
    ) -> None:
        self.what, self.fetch, self.clock, self.budget = what, fetch, clock, budget
        self.max_age_days = max_age_days

    def is_fresh(self, fetched_on: str | None) -> bool:
        if fetched_on is None:
            return False
        age = self.clock.today().diff(pendulum.Date.fromisoformat(fetched_on)).in_days()
        return age < self.max_age_days

    def load(self, symbols: Sequence[str], state: dict[str, str]) -> Iterator[list[dict[str, Any]]]:
        failed: list[str] = []
        skipped: list[str] = []
        today = self.clock.today().isoformat()
        for symbol in symbols:
            if self.is_fresh(state.get(symbol)):
                continue
            if self.budget.exhausted():
                skipped.append(symbol)
                continue
            try:
                rows = self.fetch(symbol)
            except Exception as error:
                log.info("Yahoo %s: %s failed: %s", self.what, symbol, error)
                failed.append(symbol)
                continue
            state[symbol] = today
            if rows:
                yield [row.row() for row in rows]
        report_incomplete(self.what, failed, "request failed")
        report_incomplete(self.what, skipped, "time budget used up; the next run continues")


def mapped_underlyings() -> list[str]:
    """US tickers of the CEDEARs in the mapping table, of US holdings and the benchmark."""
    with sqlmodel.Session(db.get_engine()) as session:
        book = holdings.load_book(session)
        held = [row.symbol for row in book.holdings if row.kind is app_models.HoldingKind.us]
        return list(
            dict.fromkeys([*cedears.mapped_us_symbols(session), *held, book.policy.benchmark])
        )


LOCAL_SUFFIX = ".BA"
LOCAL_PANELS = ("leading-equity", "general-equity")


def byma_local_stocks(store: warehouse.Warehouse | None = None) -> list[str]:
    """Yahoo tickers (``GGAL.BA``) of the peso lines of BYMA's equity panels."""
    store = store or warehouse.get_warehouse()
    if "instruments" not in store.tables("byma"):
        return []
    frame = store.frame(
        f"""
        SELECT DISTINCT symbol FROM {warehouse.quote("byma", "instruments")}
        WHERE panel IN (:leading, :general) AND currency = 'ARS'
        ORDER BY symbol
        """,
        leading=LOCAL_PANELS[0],
        general=LOCAL_PANELS[1],
    )
    return [f"{symbol}{LOCAL_SUFFIX}" for symbol in frame["symbol"].to_list()]


@dlt.source(name="yahoo_market")
def yahoo_market_source(
    top: int = 500,
    screen_pool: int = 1000,
    min_market_cap: float = 2e9,
    etfs: Sequence[str] = universe.DEFAULT_ETFS,
    symbols: Sequence[str] = (),
    include_cedears: bool = True,
    years: int = 5,
    lookback_days: int = 5,
    batch_size: int = 50,
    budget_minutes: float = 30,
    fundamentals: bool = True,
    local_fundamentals: bool = True,
    earnings: bool = True,
    snapshot_max_age_days: int = 6,
    earnings_limit: int = 12,
    delay: float = 0.3,
    recover_from: str | None = None,
    recover_to: str | None = None,
    api: client.YahooApi | None = None,
    underlyings: Callable[[], list[str]] = mapped_underlyings,
    local_stocks: Callable[[], list[str]] = byma_local_stocks,
    clock: market.MarketClock = market.NYSE,
    budget_clock: Callable[[], float] = time.monotonic,
) -> list[dlt.sources.DltResource]:
    """Candles (``candles``), the universe (``instruments``), ``fundamentals`` and ``earnings``.

    ``top`` stocks by traded value are picked from the ``screen_pool`` largest
    US companies above ``min_market_cap`` (``top=0`` skips the screener). The
    first load of a ticker goes back ``years``; later loads re-read the last
    ``lookback_days``. Fundamentals and earnings are fetched again once they
    are ``snapshot_max_age_days`` old. ``recover_from`` / ``recover_to``
    (inclusive dates) make a recovery run: candles of that range only, cursors
    untouched, no snapshots. ``local_fundamentals`` adds the fundamentals of
    BYMA's local stocks (``GGAL.BA``; read after the ``byma-candles`` load).
    ``api``, ``underlyings``, ``local_stocks`` and the clocks are injected by tests.
    """
    yahoo = api or client.YFinanceClient(delay=delay)
    screened = yahoo.most_traded(screen_pool, min_market_cap) if top > 0 else []
    if top > 0 and not screened:
        log.warning("Yahoo screener returned no stocks", extra=logs.INCOMPLETE)
    members = universe.build_universe(
        screened, top, etfs, underlyings() if include_cedears else [], symbols
    )
    tickers = [member.symbol for member in members]
    log.info("Yahoo universe: %d ticker(s)", len(tickers))
    budget = Budget(budget_minutes, budget_clock)
    recover = (
        (
            pendulum.Date.fromisoformat(recover_from),
            pendulum.Date.fromisoformat(recover_to) if recover_to else clock.today(),
        )
        if recover_from
        else None
    )
    seen_at = clock.now().in_tz("UTC")

    @dlt.resource(write_disposition="replace", schema_contract=SCHEMA_CONTRACT)
    def instruments() -> Iterator[list[dict[str, Any]]]:
        yield [
            models.Instrument(
                symbol=member.symbol,
                name=member.quote.name or member.quote.short_name if member.quote else None,
                quote_type=member.quote.quote_type if member.quote else None,
                exchange=member.quote.exchange if member.quote else None,
                currency=member.quote.currency if member.quote else None,
                dollar_volume=member.quote.dollar_volume() if member.quote else None,
                reasons=",".join(member.reasons),
                last_seen_at=seen_at,
            ).row()
            for member in members
        ]

    @dlt.resource(
        write_disposition="merge",
        primary_key=("symbol", "trade_date"),
        schema_contract=SCHEMA_CONTRACT,
        columns={"trade_date": {"data_type": "date"}, "volume": {"data_type": "bigint"}},
    )
    def candles() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state().setdefault(LOADED_UNTIL, {})
        loader = CandleLoader(yahoo, clock, budget, years, lookback_days, batch_size)
        yield from loader.load(tickers, state, recover)

    def fetch_fundamentals(symbol: str) -> list[models.YahooRow]:
        return [yahoo.fundamentals(symbol, clock.today())]

    def fetch_earnings(symbol: str) -> list[models.YahooRow]:
        return list(yahoo.earnings(symbol, earnings_limit))

    @dlt.resource(
        name="fundamentals",
        write_disposition="merge",
        primary_key=("symbol", "as_of"),
        schema_contract=SCHEMA_CONTRACT,
        columns={"as_of": {"data_type": "date"}},
    )
    def fundamentals_resource() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state().setdefault(FETCHED_ON, {})
        loader = SnapshotLoader(
            "fundamentals", fetch_fundamentals, clock, budget, snapshot_max_age_days
        )
        local_tickers = local_stocks() if local_fundamentals else []
        if local_tickers:
            log.info("Yahoo fundamentals: %d local stock(s) (.BA)", len(local_tickers))
        yield from loader.load([*tickers, *local_tickers], state)

    stocks = [member.symbol for member in members if not member.is_etf()]

    @dlt.resource(
        name="earnings",
        write_disposition="merge",
        primary_key=("symbol", "earnings_at"),
        schema_contract=SCHEMA_CONTRACT,
    )
    def earnings_resource() -> Iterator[list[dict[str, Any]]]:
        state = dlt.current.resource_state().setdefault(FETCHED_ON, {})
        loader = SnapshotLoader("earnings", fetch_earnings, clock, budget, snapshot_max_age_days)
        yield from loader.load(stocks, state)

    resources = [instruments(), candles()]
    if fundamentals and recover is None:
        resources.append(fundamentals_resource())
    if earnings and recover is None:
        resources.append(earnings_resource())
    return resources
