"""dlt sources for BYMA Open Data: OHLCV candles and market snapshots."""

import functools
import logging
import re
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import dlt
from dlt.extract.resource import DltResource

from app.etl.sources.byma.client import BymaClient
from app.etl.sources.byma.endpoints import HISTORY, INDEX_HISTORY, PANELS, QUOTE, Endpoint
from app.etl.sources.byma.transforms import (
    INTRADAY_RESOLUTIONS,
    MARKET_TZ,
    RESOLUTIONS,
    closed_day_reason,
    has_trading,
    history_symbol,
    history_to_rows,
    is_daily_series,
    is_weekend,
    is_zero_bar,
    market_today,
    normalise_panel_row,
    normalise_quote,
    parse_settlement,
)

log = logging.getLogger(__name__)

# New columns are fine; a column changing type means the API changed: fail loudly.
# History older than ~2 years is not served (windows before it answer
# "no_data" or "error" with a blank errmsg). Verified live 2026-10-24.
MAX_HISTORY_DAYS = 730

SCHEMA_CONTRACT: Any = {"columns": "evolve", "data_type": "freeze"}

CANDLE_KEY = ("symbol", "settlement", "resolution", "ts_utc")
INDEX_CANDLE_KEY = ("symbol", "resolution", "ts_utc")  # indices have no settlement
CANDLE_COLUMNS: Any = {
    "symbol": {"data_type": "text", "nullable": False},
    "settlement": {"data_type": "text"},
    "resolution": {"data_type": "text", "nullable": False},
    "ts_utc": {"data_type": "timestamp", "nullable": False},
    "trade_date": {"data_type": "date"},
    **{p: {"data_type": "double"} for p in ("open", "high", "low", "close")},
    "volume": {"data_type": "bigint"},
}
SNAPSHOT_COLUMNS: Any = {
    "snapshot_at": {"data_type": "timestamp"},
    "volume": {"data_type": "bigint"},
    "turnover": {"data_type": "double"},
    "last_price": {"data_type": "double"},
    "trade_time": {"data_type": "time"},
}


def market_start(day: str | date) -> datetime:
    """Midnight Buenos Aires of ``day`` as an aware UTC datetime."""
    d = date.fromisoformat(day) if isinstance(day, str) else day
    return datetime(d.year, d.month, d.day, tzinfo=MARKET_TZ).astimezone(UTC)


def first_load_start(start_date: str | None, backfill_days: int, max_history_days: int) -> datetime:
    """Where a series' first load begins, clamped to what the API still serves."""
    today = datetime.now(MARKET_TZ).date()
    start = market_start(start_date or today - timedelta(days=backfill_days))
    oldest = market_start(today - timedelta(days=max_history_days))
    if start < oldest:
        log.warning("start %s is beyond BYMA's history retention; using %s", start, oldest)
        return oldest
    return start


def date_chunks(start: datetime, end: datetime, days: int) -> Iterator[tuple[int, int]]:
    """Split ``[start, end]`` into consecutive ``(from, to)`` Unix-second windows."""
    step = timedelta(days=days)
    cursor = start
    while cursor < end:
        upper = min(cursor + step, end)
        yield int(cursor.timestamp()), int(upper.timestamp())
        cursor = upper


def format_days(days: Sequence[date], limit: int = 5) -> str:
    """``2026-04-07, 2026-04-08 (+3 more)``"""
    shown = ", ".join(d.isoformat() for d in sorted(days)[:limit])
    return shown + (f" (+{len(days) - limit} more)" if len(days) > limit else "")


def _slug(*parts: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", "_".join(parts).lower()).strip("_")


def discover_symbols(client: BymaClient, panels: Sequence[str], settlement: str) -> list[str]:
    """Ticker universe from the panel endpoints, filtered by settlement."""
    _, label = parse_settlement(settlement)
    found: dict[str, None] = {}
    for panel in panels:
        for raw in client.call(PANELS[panel]) or []:
            row = normalise_panel_row(raw)
            if row.get("symbol") and row.get("settlement") == label:
                found[row["symbol"]] = None
    return list(found)


def _candle_resource(
    client: BymaClient,
    *,
    table: str,
    endpoint: Endpoint,
    symbol: str,
    settlement: str | None,
    resolution: str,
    start: datetime,
    chunk_days: int,
    lookback: timedelta,
    market_open: Any,
) -> DltResource:
    """One resource per series, so each keeps its own incremental cursor."""
    api_symbol = history_symbol(symbol, settlement) if settlement else symbol
    intraday = resolution in INTRADAY_RESOLUTIONS
    columns = (
        CANDLE_COLUMNS
        if settlement
        else {k: v for k, v in CANDLE_COLUMNS.items() if k != "settlement"}
    )

    @dlt.resource(
        name=_slug(table, symbol, settlement or "", resolution),
        table_name=table,
        write_disposition="merge",
        primary_key=CANDLE_KEY if settlement else INDEX_CANDLE_KEY,
        columns=columns,
        schema_contract=SCHEMA_CONTRACT,
        parallelized=True,
    )
    def series(
        ts: dlt.sources.incremental[datetime] = dlt.sources.incremental(
            "ts_utc", initial_value=start, lag=lookback.total_seconds()
        ),
    ) -> Iterator[list[dict[str, Any]]]:
        now = datetime.now(UTC)
        loaded_until = ts.get_state().get("last_value")
        if (
            intraday
            and loaded_until is not None
            and loaded_until.astimezone(MARKET_TZ).date() == now.astimezone(MARKET_TZ).date()
            and not market_open()
        ):
            log.info(
                "Skipping %s %s: market closed and today already loaded", api_symbol, resolution
            )
            return
        # last_value already has the lookback lag applied (re-fetches late corrections).
        begin = ts.last_value or start
        loaded, zero_days, weekend_days, served_daily = 0, [], [], False
        for frm, to in date_chunks(begin, now, chunk_days):
            payload = client.call(
                endpoint,
                params={"symbol": api_symbol, "resolution": resolution, "from": frm, "to": to},
            )
            log.debug("BYMA %s %s %s..%s", api_symbol, resolution, frm, to)
            rows = history_to_rows(payload, symbol, settlement, resolution)
            if intraday and rows and is_daily_series(rows):
                # Observed live (2026-10): the free endpoint answers intraday
                # resolutions with daily bars. Don't store them mislabelled.
                served_daily = True
                continue
            kept = []
            for row in rows:
                if is_zero_bar(row):
                    zero_days.append(row["trade_date"])
                    continue
                if is_weekend(row["trade_date"]):
                    weekend_days.append(row["trade_date"])
                if not settlement:
                    del row["settlement"]
                kept.append(row)
            if kept:
                loaded += len(kept)
                yield kept

        label = f"{api_symbol} {resolution}"
        if served_daily:
            log.warning("%s: BYMA served daily bars for an intraday resolution; skipped", label)
        if zero_days:
            weekends = sum(map(is_weekend, zero_days))
            log.warning(
                "%s: dropped %d all-zero bar(s) (no prices, no volume) on %s%s",
                label,
                len(zero_days),
                format_days(zero_days),
                f"; {weekends} on weekends" if weekends else "",
            )
        if weekend_days:
            log.warning(
                "%s: %d bar(s) with data dated on a weekend (kept, unexpected): %s",
                label,
                len(weekend_days),
                format_days(weekend_days),
            )
        log.info("%s: %d bar(s) from %s", label, loaded, begin.date())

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
    max_history_days: int = MAX_HISTORY_DAYS,
) -> list[DltResource]:
    """OHLCV candles per (symbol, settlement, resolution) into ``candles``.

    The first load of a series starts ``backfill_days`` ago (or at
    ``start_date`` when given); later loads are incremental.

    ``symbols`` empty means every ticker listed in ``panels`` for ``settlement``.
    ``include_indices`` (e.g. ``["M"]`` for S&P Merval) loads ``index_candles``.
    """
    for r in resolutions:
        if r not in RESOLUTIONS:
            raise ValueError(f"Unknown resolution {r!r}. Use one of {RESOLUTIONS}.")
    _, label = parse_settlement(settlement)
    client = BymaClient(timeout=timeout, delay=delay, max_concurrency=workers)
    tickers = [s.strip().upper() for s in symbols if s.strip()] or discover_symbols(
        client, panels, label
    )
    start = first_load_start(start_date, backfill_days, max_history_days)
    market_open = functools.cache(client.market_open)

    def spec(resolution: str) -> dict[str, Any]:
        intraday = resolution in INTRADAY_RESOLUTIONS
        return {
            "resolution": resolution,
            "start": start,
            "chunk_days": chunk_days_intraday if intraday else chunk_days_daily,
            "lookback": timedelta(days=lookback_days_intraday if intraday else lookback_days_daily),
            "market_open": market_open,
        }

    resources = [
        _candle_resource(
            client, table="candles", endpoint=HISTORY, symbol=s, settlement=label, **spec(r)
        )
        for s in dict.fromkeys(tickers)
        for r in resolutions
    ]
    resources += [
        _candle_resource(
            client,
            table="index_candles",
            endpoint=INDEX_HISTORY,
            symbol=i,
            settlement=None,
            **spec(r),
        )
        for i in dict.fromkeys(include_indices)
        for r in resolutions
    ]
    return resources


@dlt.source(name="byma_snapshots")
def byma_snapshots_source(
    symbols: Sequence[str] = (),
    settlement: str = "24HS",
    panels: Sequence[str] = tuple(PANELS),
    delay: float = 0.2,
    timeout: float = 20,
    skip_untraded: bool = True,
) -> list[DltResource]:
    """Point-in-time quotes (per configured symbol) and full panel snapshots.

    Run on a schedule during market hours to build an intraday series of
    cumulative volume. ``instruments`` is the ticker universe seen in panels.
    ``skip_untraded`` drops snapshot rows with no price and no volume (outside
    trading days BYMA zeroes every row); ``instruments`` always gets all rows.
    """
    unknown = set(panels) - set(PANELS)
    if unknown:
        raise ValueError(f"Unknown panels {sorted(unknown)}. Available: {sorted(PANELS)}")
    code, _ = parse_settlement(settlement)
    client = BymaClient(timeout=timeout, delay=delay)
    tickers = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))

    snapshot_at = datetime.now(UTC)

    @functools.cache
    def fetch_panel(panel: str) -> list[dict[str, Any]]:
        # Shared by `panels` and `instruments`: one request per panel per run.
        return [
            {**normalise_panel_row(r), "panel": panel, "snapshot_at": snapshot_at}
            for r in client.call(PANELS[panel]) or []
        ]

    def keep(rows: list[dict[str, Any]], what: str) -> list[dict[str, Any]]:
        """Drop untraded rows; warn when a whole answer is zeros (market closed)."""
        if not rows:
            log.warning("BYMA returned no rows for %s", what)
            return []
        traded = [r for r in rows if has_trading(r)]
        if not traded:
            log.warning(
                "%s: all %d row(s) are zero (%s); %s",
                what,
                len(rows),
                closed_day_reason(market_today()),
                "nothing appended" if skip_untraded else "kept (skip_untraded is off)",
            )
        elif len(traded) < len(rows):
            log.debug("%s: %d untraded row(s)", what, len(rows) - len(traded))
        log.info("%s: %d row(s)", what, len(traded) if skip_untraded else len(rows))
        return traded if skip_untraded else rows

    @dlt.resource(
        write_disposition="append", columns=SNAPSHOT_COLUMNS, schema_contract=SCHEMA_CONTRACT
    )
    def quotes() -> Iterator[list[dict[str, Any]]]:
        for symbol in tickers:
            rows = client.call(QUOTE, body={"symbol": symbol, "settlementType": code}) or []
            rows = [{**normalise_quote(r), "snapshot_at": snapshot_at} for r in rows]
            yield keep(rows, f"quote {symbol} {settlement}")

    @dlt.resource(
        name="panels",
        write_disposition="append",
        columns=SNAPSHOT_COLUMNS,
        schema_contract=SCHEMA_CONTRACT,
    )
    def panel_rows() -> Iterator[list[dict[str, Any]]]:
        for panel in panels:
            yield keep(fetch_panel(panel), f"panel {panel}")

    @dlt.resource(
        write_disposition="merge",
        primary_key=("symbol", "settlement"),
        schema_contract=SCHEMA_CONTRACT,
    )
    def instruments() -> Iterator[list[dict[str, Any]]]:
        for panel in panels:
            yield [
                {
                    "symbol": r["symbol"],
                    "settlement": r.get("settlement"),
                    "panel": r["panel"],
                    "security_type": r.get("security_type"),
                    "security_sub_type": r.get("security_sub_type"),
                    "currency": r.get("currency"),
                    "market": r.get("market"),
                    "last_seen_at": r["snapshot_at"],
                }
                for r in fetch_panel(panel)
            ]

    return [quotes, panel_rows, instruments]
