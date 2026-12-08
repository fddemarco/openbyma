"""Data coverage per market date and source (BYMA, NYSE through Yahoo), and the runs behind it.

A day's status per source compares the tickers loaded that day with the
source's typical day: ``complete`` (at least ``COMPLETE_SHARE`` of it),
``partial``, ``missing`` (a trading day with nothing loaded), ``closed``
(weekend or exchange holiday) or ``pending`` (today and later). Missing and
partial days are what recovery runs are for.
"""

import datetime
import enum
import statistics

import fastapi
import pendulum
import pydantic
import sqlmodel
from pydantic_extra_types import pendulum_dt

from app import db, market, models, warehouse

router = fastapi.APIRouter(prefix="/calendar", tags=["calendar"])

MAX_RANGE_DAYS = 400
# A day with fewer tickers than this share of a typical day is partial.
COMPLETE_SHARE = 0.9
# How far back the typical day is measured (trading days with data).
TYPICAL_WINDOW_DAYS = 90


class SourceKey(enum.StrEnum):
    byma = "byma"
    yahoo = "yahoo"


class DayStatus(enum.StrEnum):
    complete = "complete"
    partial = "partial"
    missing = "missing"
    closed = "closed"
    pending = "pending"


class SourceSpec(pydantic.BaseModel):
    """Where one source's daily candles live and which exchange calendar applies."""

    model_config = pydantic.ConfigDict(arbitrary_types_allowed=True)

    key: SourceKey
    label: str
    pipeline_source: str  # key in app.etl.SOURCES
    dataset: str
    daily_filter: str  # SQL condition selecting daily bars in the candles table
    has_currency: bool  # the source has an instruments table with a currency column
    clock: market.MarketCalendar


SOURCES = (
    SourceSpec(
        key=SourceKey.byma,
        label="BYMA",
        pipeline_source="byma_candles",
        dataset="byma",
        daily_filter="resolution = 'D'",
        has_currency=True,
        clock=market.BYMA,
    ),
    SourceSpec(
        key=SourceKey.yahoo,
        label="NYSE / Nasdaq (Yahoo)",
        pipeline_source="yahoo_market",
        dataset="yahoo",
        daily_filter="1 = 1",
        has_currency=False,
        clock=market.NYSE,
    ),
)


class SourceDay(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    source: SourceKey
    status: DayStatus
    tickers: int  # tickers with a daily bar that day
    expected: int  # tickers on a typical day of this source
    holiday: str | None = None


class CoverageDay(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    date: datetime.date
    weekend: bool
    sources: list[SourceDay]


class SourceSummary(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    source: SourceKey
    label: str
    pipeline_id: int | None  # the pipeline that loads it (for recovery runs)
    first_date: datetime.date | None  # whole dataset
    last_date: datetime.date | None
    expected: int
    counts: dict[DayStatus, int]  # days per status in the requested range


class RunEntry(models.RunRead):
    pipeline_name: str
    source: SourceKey | None


class Calendar(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    start: datetime.date
    end: datetime.date
    sources: list[SourceSummary]
    days: list[CoverageDay]
    runs: list[RunEntry]  # runs of the sources' pipelines started in the range, newest first


class TickerDay(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    currency: str | None
    close: float
    volume: int
    turnover: float  # close * volume, in the ticker's currency
    change: float | None  # fraction vs the previous traded close


class DayDetail(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    date: datetime.date
    source: SourceKey
    most_traded: list[TickerDay]
    gainers: list[TickerDay]
    losers: list[TickerDay]


class _CandleDay(pydantic.BaseModel):
    trade_date: pendulum_dt.Date
    tickers: int


class _Coverage(pydantic.BaseModel):
    first_date: pendulum_dt.Date | None
    last_date: pendulum_dt.Date | None


def spec_of(key: SourceKey) -> SourceSpec:
    return next(spec for spec in SOURCES if spec.key == key)


class CoverageBuilder:
    """Coverage of every source over a date range, plus the runs of their pipelines."""

    def __init__(
        self,
        session: sqlmodel.Session,
        store: warehouse.Warehouse,
        today: pendulum.Date,
        sources: tuple[SourceSpec, ...] = SOURCES,
    ) -> None:
        self.session, self.store, self.today, self.sources = session, store, today, sources

    def candles(self, spec: SourceSpec) -> str | None:
        if "candles" not in self.store.tables(spec.dataset):
            return None
        return warehouse.quote(spec.dataset, "candles")

    def tickers_per_day(
        self, spec: SourceSpec, start: pendulum.Date, end: pendulum.Date
    ) -> dict[pendulum.Date, int]:
        table = self.candles(spec)
        if table is None:
            return {}
        rows = self.store.rows(
            _CandleDay,
            f"""
            SELECT trade_date, count(DISTINCT symbol) AS tickers FROM {table}
            WHERE {spec.daily_filter} AND trade_date BETWEEN :start AND :end
            GROUP BY trade_date
            """,
            start=start,
            end=end,
        )
        return {row.trade_date: row.tickers for row in rows}

    def coverage(self, spec: SourceSpec) -> _Coverage:
        table = self.candles(spec)
        if table is None:
            return _Coverage(first_date=None, last_date=None)
        (coverage,) = self.store.rows(
            _Coverage,
            f"SELECT min(trade_date) AS first_date, max(trade_date) AS last_date FROM {table} "
            f"WHERE {spec.daily_filter}",
        )
        return coverage

    def status(
        self, spec: SourceSpec, day: pendulum.Date, tickers: int, expected: int
    ) -> DayStatus:
        if not spec.clock.is_trading_day(day):
            return DayStatus.closed
        if day >= self.today:
            return DayStatus.pending if tickers == 0 else DayStatus.complete
        if tickers == 0:
            return DayStatus.missing
        return DayStatus.complete if tickers >= COMPLETE_SHARE * expected else DayStatus.partial

    def pipelines(self) -> dict[str, models.Pipeline]:
        """The first pipeline per source key in ``app.etl.SOURCES`` (by id)."""
        found: dict[str, models.Pipeline] = {}
        query = sqlmodel.select(models.Pipeline).order_by(sqlmodel.col(models.Pipeline.id))
        for pipeline in self.session.exec(query).all():
            found.setdefault(pipeline.source, pipeline)
        return found

    def runs(
        self, start: pendulum.Date, end: pendulum.Date, pipelines: dict[str, models.Pipeline]
    ) -> list[RunEntry]:
        by_id = {
            models.require_id(pipeline): (pipeline, spec.key)
            for spec in self.sources
            if (pipeline := pipelines.get(spec.pipeline_source)) is not None
        }
        if not by_id:
            return []
        lower = pendulum.datetime(start.year, start.month, start.day).subtract(days=1)
        upper = pendulum.datetime(end.year, end.month, end.day).add(days=2)
        query = (
            sqlmodel.select(models.Run)
            .where(
                sqlmodel.col(models.Run.pipeline_id).in_(list(by_id)),
                models.Run.started_at >= lower,
                models.Run.started_at < upper,
            )
            .order_by(sqlmodel.col(models.Run.id).desc())
        )
        entries: list[RunEntry] = []
        for run in self.session.exec(query).all():
            pipeline, key = by_id[run.pipeline_id]
            if start <= market.BYMA.market_date_of(run.started_at) <= end:
                entries.append(
                    RunEntry.model_validate(
                        {**run.model_dump(), "pipeline_name": pipeline.name, "source": key}
                    )
                )
        return entries

    def calendar(self, start: pendulum.Date, end: pendulum.Date) -> Calendar:
        dates = [start.add(days=i) for i in range((end - start).in_days() + 1)]
        pipelines = self.pipelines()
        per_source: dict[SourceKey, list[SourceDay]] = {}
        summaries: list[SourceSummary] = []
        for spec in self.sources:
            window_start = min(start, self.today.subtract(days=TYPICAL_WINDOW_DAYS))
            counts = self.tickers_per_day(spec, window_start, end)
            recent = [
                n
                for day, n in counts.items()
                if n > 0 and spec.clock.is_trading_day(day) and day >= window_start
            ]
            expected = int(statistics.median(recent)) if recent else 0
            days = [
                SourceDay(
                    source=spec.key,
                    status=self.status(spec, day, counts.get(day, 0), expected),
                    tickers=counts.get(day, 0),
                    expected=expected,
                    holiday=spec.clock.holiday(day),
                )
                for day in dates
            ]
            per_source[spec.key] = days
            coverage = self.coverage(spec)
            pipeline = pipelines.get(spec.pipeline_source)
            summaries.append(
                SourceSummary(
                    source=spec.key,
                    label=spec.label,
                    pipeline_id=pipeline.id if pipeline else None,
                    first_date=coverage.first_date,
                    last_date=coverage.last_date,
                    expected=expected,
                    counts={
                        status: sum(day.status == status for day in days) for status in DayStatus
                    },
                )
            )
        return Calendar(
            start=start,
            end=end,
            sources=summaries,
            days=[
                CoverageDay(
                    date=day,
                    weekend=market.is_weekend(day),
                    sources=[per_source[spec.key][i] for spec in self.sources],
                )
                for i, day in enumerate(dates)
            ],
            runs=self.runs(start, end, pipelines),
        )

    def movers(
        self, spec: SourceSpec, day: pendulum.Date, where: str, order_by: str, top: int
    ) -> list[TickerDay]:
        """Tickers traded on ``day`` (turnover, change vs previous traded close), filtered."""
        table = self.candles(spec)
        if table is None:
            return []
        has_instruments = spec.has_currency and "instruments" in self.store.tables(spec.dataset)
        currency = (
            f"(SELECT i.currency FROM {warehouse.quote(spec.dataset, 'instruments')} AS i "
            "WHERE i.symbol = t.symbol LIMIT 1)"
            if has_instruments
            else "CAST(NULL AS TEXT)"
        )
        partition = "symbol, settlement" if spec.key == SourceKey.byma else "symbol"
        return self.store.rows(
            TickerDay,
            f"""
            SELECT * FROM (
                SELECT symbol, {currency} AS currency, close, volume,
                       close * volume AS turnover, change
                FROM (
                    SELECT symbol, trade_date, close, volume,
                           close / lag(close) OVER (PARTITION BY {partition}
                                                    ORDER BY trade_date) - 1 AS change
                    FROM {table}
                    WHERE {spec.daily_filter} AND volume > 0 AND close > 0
                        AND trade_date <= :day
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

    def day_detail(self, key: SourceKey, day: pendulum.Date, top: int) -> DayDetail:
        spec = spec_of(key)
        local_currency = "coalesce(currency, 'ARS') = 'ARS'" if key == SourceKey.byma else "1 = 1"
        return DayDetail(
            date=day,
            source=key,
            most_traded=self.movers(spec, day, local_currency, "turnover DESC", top),
            gainers=self.movers(spec, day, "change > 0", "change DESC", top),
            losers=self.movers(spec, day, "change < 0", "change ASC", top),
        )


def get_today() -> pendulum.Date:
    """Today in Buenos Aires; tests override this dependency to pin it."""
    return market.BYMA.today()


@router.get("")
def get_calendar(
    start: datetime.date | None = None,
    end: datetime.date | None = None,
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> Calendar:
    """Coverage per day and source for ``[start, end]`` (default: the current month)."""
    range_start = market.as_date(start) if start else today.start_of("month")
    range_end = market.as_date(end) if end else range_start.end_of("month")
    if range_end < range_start:
        raise fastapi.HTTPException(422, "end must be on or after start")
    if (range_end - range_start).in_days() >= MAX_RANGE_DAYS:
        raise fastapi.HTTPException(422, f"Range too long (max {MAX_RANGE_DAYS} days)")
    return CoverageBuilder(session, store, today).calendar(range_start, range_end)


@router.get("/{day}")
def get_day(
    day: datetime.date,
    source: SourceKey = SourceKey.byma,
    top: int = fastapi.Query(10, ge=1, le=50),
    session: sqlmodel.Session = fastapi.Depends(db.get_session),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
    today: pendulum.Date = fastapi.Depends(get_today),
) -> DayDetail:
    """Most traded tickers and the biggest movers of one source on one market date."""
    return CoverageBuilder(session, store, today).day_detail(source, market.as_date(day), top)
