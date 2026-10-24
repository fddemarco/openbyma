"""Per-day overview of what data exists and what the pipelines did.

Combines the BYMA tables in DuckDB (candles, index candles, snapshots) with
run history in SQLite, keyed by Buenos Aires market date.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import get_session
from app.etl.sources.byma.transforms import MARKET_TZ
from app.models import READ_CONFIG, Pipeline, Run, RunRead, RunStatus
from app.routers.data import _quote
from app.warehouse import cursor

router = APIRouter(prefix="/calendar", tags=["calendar"])

MAX_RANGE_DAYS = 400
INDEX_SYMBOL = "M"  # S&P Merval
# A larger one-day index move is treated as a series break (rebase), not a return.
INDEX_BREAK = 0.5


class CalendarDay(BaseModel):
    model_config = READ_CONFIG

    date: date
    weekend: bool
    tickers: int = 0  # tickers with a daily bar that day
    traded: int = 0  # of those, bars with volume > 0
    index_close: float | None = None
    index_change: float | None = None  # fraction vs the previous non-zero index close
    index_break: bool = False  # |move| > INDEX_BREAK: rebase or glitch, change withheld
    snapshots: int = 0  # distinct snapshot times (panels or quotes)
    runs: int = 0
    runs_failed: int = 0
    runs_with_warnings: int = 0
    rows_loaded: int = 0


class CalendarSummary(BaseModel):
    model_config = READ_CONFIG

    first_date: date | None = None  # first/last day with candles, whole dataset
    last_date: date | None = None
    trading_days: int = 0  # days with candles in the requested range
    tickers: int = 0  # distinct tickers with candles in the range
    bars: int = 0
    snapshots: int = 0
    runs: int = 0
    runs_failed: int = 0
    runs_with_warnings: int = 0
    last_run_at: datetime | None = None  # whole history
    last_success_at: datetime | None = None


class Calendar(BaseModel):
    model_config = READ_CONFIG

    start: date
    end: date
    dataset: str
    max_traded: int  # busiest day in the range, for shading
    days: list[CalendarDay]
    summary: CalendarSummary


class TickerDay(BaseModel):
    model_config = READ_CONFIG

    symbol: str
    currency: str | None
    close: float
    volume: int
    turnover: float  # close * volume, in the ticker's currency
    change: float | None  # fraction vs the previous traded close


class DayDetail(BaseModel):
    model_config = READ_CONFIG

    date: date
    day: CalendarDay
    most_traded: list[TickerDay]  # ARS tickers by turnover
    gainers: list[TickerDay]
    losers: list[TickerDay]
    runs: list[RunRead]
    pipeline_names: dict[int, str]


def _existing_tables(dataset: str) -> set[str]:
    with cursor() as cur:
        rows = cur.execute(
            "SELECT table_name FROM duckdb_tables() WHERE schema_name = ?", [dataset]
        ).fetchall()
    return {r[0] for r in rows}


def _market_date(ts: datetime) -> date:
    # SQLite hands back naive datetimes; they are stored in UTC.
    aware = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return aware.astimezone(MARKET_TZ).date()


def _bar_stats(dataset: str, tables: set[str], start: date, end: date) -> dict[date, dict]:
    out: dict[date, dict[str, Any]] = defaultdict(dict)
    with cursor() as cur:
        if "candles" in tables:
            for d, tickers, traded in cur.execute(
                f"""
                SELECT trade_date, count(DISTINCT symbol), count(*) FILTER (volume > 0)
                FROM {_quote(dataset)}.candles
                WHERE resolution = 'D' AND trade_date BETWEEN ? AND ?
                GROUP BY trade_date
                """,
                [start, end],
            ).fetchall():
                out[d].update(tickers=tickers, traded=traded)
        if "index_candles" in tables:
            for d, close, change in cur.execute(
                f"""
                SELECT trade_date, close, close / lag(close) OVER (ORDER BY trade_date) - 1
                FROM {_quote(dataset)}.index_candles
                WHERE symbol = ? AND resolution = 'D' AND close > 0
                QUALIFY trade_date BETWEEN ? AND ?
                """,
                [INDEX_SYMBOL, start, end],
            ).fetchall():
                if change is not None and abs(change) > INDEX_BREAK:
                    out[d].update(index_close=close, index_break=True)
                else:
                    out[d].update(index_close=close, index_change=change)
        snapshot_tables = [t for t in ("panels", "quotes") if t in tables]
        if snapshot_tables:
            union = " UNION ".join(
                f"SELECT snapshot_at FROM {_quote(dataset)}.{t}" for t in snapshot_tables
            )
            for d, n in cur.execute(
                f"""
                SELECT (snapshot_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS d,
                       count(DISTINCT snapshot_at)
                FROM ({union}) WHERE d BETWEEN ? AND ? GROUP BY d
                """,
                [start, end],
            ).fetchall():
                out[d]["snapshots"] = n
    return out


def _runs_by_day(runs: list[Run]) -> dict[date, dict[str, int]]:
    out: dict[date, dict[str, int]] = defaultdict(
        lambda: {"runs": 0, "runs_failed": 0, "runs_with_warnings": 0, "rows_loaded": 0}
    )
    for run in runs:
        day = out[_market_date(run.started_at)]
        day["runs"] += 1
        day["runs_failed"] += run.status == RunStatus.failed
        day["runs_with_warnings"] += bool(run.warnings)
        day["rows_loaded"] += run.rows_loaded or 0
    return out


def _runs_between(session: Session, start: date, end: date) -> list[Run]:
    # Widen by a day each side, then filter on the market date.
    lo = datetime.combine(start - timedelta(days=1), datetime.min.time(), UTC)
    hi = datetime.combine(end + timedelta(days=2), datetime.min.time(), UTC)
    runs = session.exec(
        select(Run).where(Run.started_at >= lo, Run.started_at < hi).order_by(Run.id)
    ).all()
    return [r for r in runs if start <= _market_date(r.started_at) <= end]


def _build_days(
    session: Session, dataset: str, start: date, end: date
) -> tuple[list[CalendarDay], list[Run], set[str]]:
    tables = _existing_tables(dataset)
    bars = _bar_stats(dataset, tables, start, end)
    runs = _runs_between(session, start, end)
    per_run_day = _runs_by_day(runs)
    days = []
    d = start
    while d <= end:
        days.append(
            CalendarDay(
                date=d, weekend=d.weekday() >= 5, **bars.get(d, {}), **per_run_day.get(d, {})
            )
        )
        d += timedelta(days=1)
    return days, runs, tables


@router.get("")
def get_calendar(
    start: date | None = None,
    end: date | None = None,
    dataset: str = "byma",
    session: Session = Depends(get_session),
) -> Calendar:
    """Daily aggregates for ``[start, end]`` (default: the current month, market time)."""
    today = datetime.now(MARKET_TZ).date()
    start = start or today.replace(day=1)
    end = end or (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if end < start:
        raise HTTPException(422, "end must be on or after start")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise HTTPException(422, f"Range too long (max {MAX_RANGE_DAYS} days)")

    days, runs, tables = _build_days(session, dataset, start, end)
    summary = CalendarSummary(
        trading_days=sum(d.tickers > 0 for d in days),
        bars=sum(d.tickers for d in days),
        snapshots=sum(d.snapshots for d in days),
        runs=len(runs),
        runs_failed=sum(d.runs_failed for d in days),
        runs_with_warnings=sum(d.runs_with_warnings for d in days),
    )
    if "candles" in tables:
        with cursor() as cur:
            first, last = cur.execute(
                f"SELECT min(trade_date), max(trade_date) FROM {_quote(dataset)}.candles "
                "WHERE resolution = 'D'"
            ).fetchone() or (None, None)
            (tickers,) = cur.execute(
                f"SELECT count(DISTINCT symbol) FROM {_quote(dataset)}.candles "
                "WHERE resolution = 'D' AND trade_date BETWEEN ? AND ?",
                [start, end],
            ).fetchone() or (0,)
        summary.first_date, summary.last_date, summary.tickers = first, last, tickers
    last_run = session.exec(select(Run).order_by(Run.id.desc()).limit(1)).first()
    last_ok = session.exec(
        select(Run).where(Run.status == RunStatus.success).order_by(Run.id.desc()).limit(1)
    ).first()
    summary.last_run_at = last_run.started_at if last_run else None
    summary.last_success_at = last_ok.finished_at if last_ok else None

    return Calendar(
        start=start,
        end=end,
        dataset=dataset,
        max_traded=max((d.traded for d in days), default=0),
        days=days,
        summary=summary,
    )


@router.get("/{day}")
def get_day(
    day: date,
    dataset: str = "byma",
    top: int = Query(10, ge=1, le=50),
    session: Session = Depends(get_session),
) -> DayDetail:
    """What happened on one market date: most traded tickers, movers, pipeline runs."""
    (summary,), runs, tables = _build_days(session, dataset, day, day)
    most_traded: list[TickerDay] = []
    gainers: list[TickerDay] = []
    losers: list[TickerDay] = []
    if "candles" in tables:
        currency = (
            f"(SELECT i.currency FROM {_quote(dataset)}.instruments i "
            "WHERE i.symbol = c.symbol AND i.settlement = c.settlement LIMIT 1)"
            if "instruments" in tables
            else "NULL"
        )
        with cursor() as cur:
            rows = cur.execute(
                f"""
                WITH traded AS (
                    SELECT symbol, settlement, trade_date, close, volume,
                           close / lag(close) OVER (PARTITION BY symbol, settlement
                                                    ORDER BY trade_date) - 1 AS change
                    FROM {_quote(dataset)}.candles c
                    WHERE resolution = 'D' AND volume > 0 AND close > 0 AND trade_date <= ?
                )
                SELECT symbol, {currency} AS currency, close, volume, close * volume, change
                FROM traded c WHERE trade_date = ?
                """,
                [day, day],
            ).fetchall()
        tickers = [
            TickerDay(symbol=s, currency=cur_, close=c, volume=v, turnover=t, change=ch)
            for s, cur_, c, v, t, ch in rows
        ]
        ars = [t for t in tickers if t.currency in (None, "ARS")]
        most_traded = sorted(ars, key=lambda t: t.turnover, reverse=True)[:top]
        moved = [t for t in tickers if t.change is not None]
        gainers = sorted((t for t in moved if t.change > 0), key=lambda t: -t.change)[:top]
        losers = sorted((t for t in moved if t.change < 0), key=lambda t: t.change)[:top]

    names = {p.id: p.name for p in session.exec(select(Pipeline)).all() if p.id is not None}
    return DayDetail(
        date=day,
        day=summary,
        most_traded=most_traded,
        gainers=gainers,
        losers=losers,
        runs=[RunRead.model_validate(r) for r in reversed(runs)],
        pipeline_names=names,
    )
