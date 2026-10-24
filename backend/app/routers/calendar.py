"""Per-day overview of what data exists and what the pipelines did.

Combines the BYMA tables in DuckDB (candles, index candles, snapshots) with
run history in SQLite, keyed by Buenos Aires market date.
"""

from datetime import date, datetime

import pendulum
from fastapi import APIRouter, Depends, HTTPException, Query
from pendulum import Date
from pydantic import BaseModel
from pydantic_extra_types.pendulum_dt import Date as PDate
from sqlglot import exp
from sqlmodel import Session, col, select

from app.db import get_session
from app.market import BYMA, MarketClock, as_date, is_weekend
from app.models import READ_CONFIG, Pipeline, Run, RunRead, RunStatus
from app.warehouse import Warehouse, get_warehouse, quote

router = APIRouter(prefix="/calendar", tags=["calendar"])

MAX_RANGE_DAYS = 400
INDEX_SYMBOL = "M"  # S&P Merval
# A larger one-day index move is treated as a series break (rebase), not a return.
INDEX_BREAK = 0.5
ARS_ONLY = "coalesce(currency, 'ARS') = 'ARS'"  # turnover is only comparable in one currency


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


class _CandleDay(BaseModel):
    trade_date: PDate
    tickers: int
    traded: int


class _IndexDay(BaseModel):
    trade_date: PDate
    close: float
    change: float | None  # None for the first point


class _SnapshotDay(BaseModel):
    day: PDate
    snapshots: int


class _Coverage(BaseModel):
    first_date: PDate | None
    last_date: PDate | None
    tickers: int


class CalendarBuilder:
    """Builds calendar days, summaries and day details for one dataset."""

    def __init__(
        self,
        session: Session,
        warehouse: Warehouse,
        dataset: str,
        market: MarketClock = BYMA,
    ) -> None:
        self.session, self.warehouse, self.dataset, self.market = (
            session,
            warehouse,
            dataset,
            market,
        )
        self.tables = warehouse.tables(dataset)

    def _table(self, name: str) -> str:
        return quote(self.dataset, name)

    def days(self, start: Date, end: Date) -> tuple[list[CalendarDay], list[Run]]:
        """One ``CalendarDay`` per date in ``[start, end]``, plus the runs in that range."""
        days = {
            d: CalendarDay(date=d, weekend=is_weekend(d))
            for d in (start.add(days=i) for i in range((end - start).in_days() + 1))
        }
        self._add_candles(days, start, end)
        self._add_index(days, start, end)
        self._add_snapshots(days, start, end)
        runs = self._runs_between(start, end)
        for run in runs:
            day = days[self.market.market_date_of(run.started_at)]
            day.runs += 1
            day.runs_failed += run.status == RunStatus.failed
            day.runs_with_warnings += bool(run.warnings)
            day.rows_loaded += run.rows_loaded or 0
        return list(days.values()), runs

    def calendar(self, start: Date, end: Date) -> Calendar:
        days, runs = self.days(start, end)
        summary = CalendarSummary(
            trading_days=sum(d.tickers > 0 for d in days),
            bars=sum(d.tickers for d in days),
            snapshots=sum(d.snapshots for d in days),
            runs=len(runs),
            runs_failed=sum(d.runs_failed for d in days),
            runs_with_warnings=sum(d.runs_with_warnings for d in days),
        )
        if "candles" in self.tables:
            (coverage,) = self.warehouse.rows(
                _Coverage,
                f"""
                SELECT min(trade_date) AS first_date, max(trade_date) AS last_date,
                       count(DISTINCT symbol) FILTER (WHERE trade_date BETWEEN :start AND :end)
                           AS tickers
                FROM {self._table("candles")} WHERE resolution = 'D'
                """,
                start=start,
                end=end,
            )
            summary.first_date, summary.last_date = coverage.first_date, coverage.last_date
            summary.tickers = coverage.tickers
        last_run = self.session.exec(select(Run).order_by(col(Run.id).desc()).limit(1)).first()
        last_ok = self.session.exec(
            select(Run).where(Run.status == RunStatus.success).order_by(col(Run.id).desc())
        ).first()
        summary.last_run_at = last_run.started_at if last_run else None
        summary.last_success_at = last_ok.finished_at if last_ok else None
        return Calendar(
            start=start,
            end=end,
            dataset=self.dataset,
            max_traded=max((d.traded for d in days), default=0),
            days=days,
            summary=summary,
        )

    def day_detail(self, day: Date, top: int) -> DayDetail:
        (summary,), runs = self.days(day, day)
        names = {p.id: p.name for p in self.session.exec(select(Pipeline)).all() if p.id}
        return DayDetail(
            date=day,
            day=summary,
            most_traded=self._movers(
                day, "coalesce(currency, 'ARS') = 'ARS'", "turnover DESC", top
            ),
            gainers=self._movers(day, "change > 0", "change DESC", top),
            losers=self._movers(day, "change < 0", "change ASC", top),
            runs=[RunRead.model_validate(r) for r in reversed(runs)],
            pipeline_names=names,
        )

    def _add_candles(self, days: dict[Date, CalendarDay], start: Date, end: Date) -> None:
        if "candles" not in self.tables:
            return
        for c in self.warehouse.rows(
            _CandleDay,
            f"""
            SELECT trade_date, count(DISTINCT symbol) AS tickers,
                   count(*) FILTER (WHERE volume > 0) AS traded
            FROM {self._table("candles")}
            WHERE resolution = 'D' AND trade_date BETWEEN :start AND :end
            GROUP BY trade_date
            """,
            start=start,
            end=end,
        ):
            days[c.trade_date].tickers, days[c.trade_date].traded = c.tickers, c.traded

    def _add_index(self, days: dict[Date, CalendarDay], start: Date, end: Date) -> None:
        if "index_candles" not in self.tables:
            return
        # The change needs the previous point, which may be before `start`.
        for i in self.warehouse.rows(
            _IndexDay,
            f"""
            SELECT trade_date, close, change FROM (
                SELECT trade_date, close,
                       close / lag(close) OVER (ORDER BY trade_date) - 1 AS change
                FROM {self._table("index_candles")}
                WHERE symbol = :symbol AND resolution = 'D' AND close > 0
            ) AS series
            WHERE trade_date BETWEEN :start AND :end
            """,
            symbol=INDEX_SYMBOL,
            start=start,
            end=end,
        ):
            day = days[i.trade_date]
            day.index_close = i.close
            if i.change is not None and abs(i.change) > INDEX_BREAK:
                day.index_break = True
            else:
                day.index_change = i.change

    def _add_snapshots(self, days: dict[Date, CalendarDay], start: Date, end: Date) -> None:
        tables = [t for t in ("panels", "quotes") if t in self.tables]
        if not tables:
            return
        union = " UNION ".join(f"SELECT snapshot_at FROM {self._table(t)}" for t in tables)
        timezone = exp.Literal.string(self.market.timezone.name).sql()
        for snap in self.warehouse.rows(
            _SnapshotDay,
            f"""
            SELECT day, count(DISTINCT snapshot_at) AS snapshots FROM (
                SELECT snapshot_at, CAST(snapshot_at AT TIME ZONE {timezone} AS DATE) AS day
                FROM ({union}) AS snapshots
            ) AS by_day
            WHERE day BETWEEN :start AND :end
            GROUP BY day
            """,
            start=start,
            end=end,
        ):
            days[snap.day].snapshots = snap.snapshots

    def _runs_between(self, start: Date, end: Date) -> list[Run]:
        # Widen by a day each side, then filter on the market date.
        lower = pendulum.datetime(start.year, start.month, start.day).subtract(days=1)
        upper = pendulum.datetime(end.year, end.month, end.day).add(days=2)
        runs = self.session.exec(
            select(Run).where(Run.started_at >= lower, Run.started_at < upper).order_by(col(Run.id))
        ).all()
        return [r for r in runs if start <= self.market.market_date_of(r.started_at) <= end]

    def _movers(self, day: Date, where: str, order_by: str, top: int) -> list[TickerDay]:
        """Tickers traded on ``day`` (turnover, change vs previous traded close), filtered."""
        if "candles" not in self.tables:
            return []
        currency = (
            f"(SELECT i.currency FROM {self._table('instruments')} AS i "
            "WHERE i.symbol = t.symbol AND i.settlement = t.settlement LIMIT 1)"
            if "instruments" in self.tables
            else "CAST(NULL AS TEXT)"
        )
        return self.warehouse.rows(
            TickerDay,
            f"""
            SELECT * FROM (
                SELECT symbol, {currency} AS currency, close, volume,
                       close * volume AS turnover, change
                FROM (
                    SELECT symbol, settlement, trade_date, close, volume,
                           close / lag(close) OVER (PARTITION BY symbol, settlement
                                                    ORDER BY trade_date) - 1 AS change
                    FROM {self._table("candles")}
                    WHERE resolution = 'D' AND volume > 0 AND close > 0 AND trade_date <= :day
                ) AS t
                WHERE trade_date = :day
            ) AS movers
            WHERE {where}
            ORDER BY {order_by}
            LIMIT :top
            """,
            day=day,
            top=top,
        )


def get_market() -> MarketClock:
    """The market clock; tests override this dependency to pin "today"."""
    return BYMA


@router.get("")
def get_calendar(
    start: date | None = None,
    end: date | None = None,
    dataset: str = "byma",
    session: Session = Depends(get_session),
    warehouse: Warehouse = Depends(get_warehouse),
    market: MarketClock = Depends(get_market),
) -> Calendar:
    """Daily aggregates for ``[start, end]`` (default: the current month, market time)."""
    range_start = as_date(start) if start else market.today().start_of("month")
    range_end = as_date(end) if end else range_start.end_of("month")
    if range_end < range_start:
        raise HTTPException(422, "end must be on or after start")
    if (range_end - range_start).in_days() >= MAX_RANGE_DAYS:
        raise HTTPException(422, f"Range too long (max {MAX_RANGE_DAYS} days)")
    return CalendarBuilder(session, warehouse, dataset, market).calendar(range_start, range_end)


@router.get("/{day}")
def get_day(
    day: date,
    dataset: str = "byma",
    top: int = Query(10, ge=1, le=50),
    session: Session = Depends(get_session),
    warehouse: Warehouse = Depends(get_warehouse),
    market: MarketClock = Depends(get_market),
) -> DayDetail:
    """What happened on one market date: most traded tickers, movers, pipeline runs."""
    return CalendarBuilder(session, warehouse, dataset, market).day_detail(as_date(day), top)
