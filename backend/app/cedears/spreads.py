"""CEDEAR prices next to their US shares: the spread table and per-ticker comparison series.

Definitions (``ratio`` = CEDEARs per US share):
- implied CCL = pesos close x ratio / US close: the dollar rate the CEDEAR's price implies;
- gap to median = implied CCL / median implied CCL of all CEDEARs that day - 1. A CEDEAR
  above the median is expensive in pesos relative to the others;
- MEP-line gap = dollar (``D``) close x ratio / US close - 1: the premium of the MEP line
  over the US share.
"""

import datetime
import statistics
from collections.abc import Sequence

import pendulum
import pydantic
from pydantic_extra_types import pendulum_dt

from app import models, warehouse

BYMA_CANDLES = ("byma", "candles")
YAHOO_CANDLES = ("yahoo", "candles")


class Spread(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    byma_symbol: str
    us_symbol: str
    name: str | None
    ratio: float
    ratio_estimated: bool
    ars_close: float
    ars_turnover: float  # pesos traded that day
    us_close: float
    implied_ccl: float
    gap_to_median: float
    mep_close: float | None  # the D line, when it traded that day
    mep_gap: float | None


class SpreadTable(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    trade_date: datetime.date | None  # the latest day both markets traded (or the one asked)
    median_ccl: float | None
    spreads: list[Spread]
    unpriced: int  # mapped CEDEARs without a ratio or without both prices that day


class ComparePoint(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    trade_date: datetime.date
    value: float


class CompareSeries(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str  # byma_ars, byma_usd, nyse, implied_ccl
    label: str
    currency: str
    points: list[ComparePoint]


class Comparison(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    byma_symbol: str
    us_symbol: str
    name: str | None
    ratio: float | None
    series: list[CompareSeries]


class _Row(pydantic.BaseModel):
    byma_symbol: str
    ars_close: float
    ars_volume: int
    us_close: float
    mep_close: float | None


class _Date(pydantic.BaseModel):
    trade_date: pendulum_dt.Date | None


class _Point(pydantic.BaseModel):
    trade_date: pendulum_dt.Date
    value: float


def mapping_values(
    rows: Sequence[models.CedearMapping],
) -> tuple[str, dict[str, object]]:
    """A ``VALUES`` list of (byma_symbol, mep_symbol, us_symbol, ratio) and its params."""
    values = ", ".join(f"(:byma_{i}, :mep_{i}, :us_{i}, :ratio_{i})" for i in range(len(rows)))
    params: dict[str, object] = {}
    for i, row in enumerate(rows):
        params |= {
            f"byma_{i}": row.byma_symbol,
            f"mep_{i}": row.byma_symbol + "D",
            f"us_{i}": row.us_symbol,
            f"ratio_{i}": row.ratio,
        }
    return values, params


class SpreadBuilder:
    def __init__(self, store: warehouse.Warehouse) -> None:
        self.store = store

    def ready(self) -> bool:
        return "candles" in self.store.tables("byma") and "candles" in self.store.tables("yahoo")

    def latest_common_date(self, values: str, params: dict[str, object]) -> pendulum.Date | None:
        (row,) = self.store.rows(
            _Date,
            f"""
            WITH pairs (byma_symbol, mep_symbol, us_symbol, ratio) AS (VALUES {values})
            SELECT max(byma.trade_date) AS trade_date
            FROM pairs
            JOIN {warehouse.quote(*BYMA_CANDLES)} AS byma
                ON byma.symbol = pairs.byma_symbol AND byma.resolution = 'D'
                AND byma.volume > 0
            JOIN {warehouse.quote(*YAHOO_CANDLES)} AS us
                ON us.symbol = pairs.us_symbol AND us.trade_date = byma.trade_date
            """,
            **params,
        )
        return row.trade_date

    def table(
        self, mapping: Sequence[models.CedearMapping], day: pendulum.Date | None = None
    ) -> SpreadTable:
        priced = [row for row in mapping if row.ratio]
        if not priced or not self.ready():
            return SpreadTable(trade_date=None, median_ccl=None, spreads=[], unpriced=len(mapping))
        values, params = mapping_values(priced)
        day = day or self.latest_common_date(values, params)
        if day is None:
            return SpreadTable(trade_date=None, median_ccl=None, spreads=[], unpriced=len(mapping))
        rows = self.store.rows(
            _Row,
            f"""
            WITH pairs (byma_symbol, mep_symbol, us_symbol, ratio) AS (VALUES {values})
            SELECT pairs.byma_symbol, ars.close AS ars_close, ars.volume AS ars_volume,
                   us.close AS us_close, mep.close AS mep_close
            FROM pairs
            JOIN {warehouse.quote(*BYMA_CANDLES)} AS ars
                ON ars.symbol = pairs.byma_symbol AND ars.resolution = 'D'
                AND ars.trade_date = :day AND ars.volume > 0 AND ars.close > 0
            JOIN {warehouse.quote(*YAHOO_CANDLES)} AS us
                ON us.symbol = pairs.us_symbol AND us.trade_date = :day AND us.close > 0
            LEFT JOIN {warehouse.quote(*BYMA_CANDLES)} AS mep
                ON mep.symbol = pairs.mep_symbol AND mep.resolution = 'D'
                AND mep.trade_date = :day AND mep.volume > 0 AND mep.close > 0
            """,
            day=day,
            **params,
        )
        by_symbol = {row.byma_symbol: row for row in priced}
        implied = {
            row.byma_symbol: row.ars_close * (by_symbol[row.byma_symbol].ratio or 0) / row.us_close
            for row in rows
        }
        median = statistics.median(implied.values()) if implied else None
        spreads = [
            Spread(
                byma_symbol=row.byma_symbol,
                us_symbol=by_symbol[row.byma_symbol].us_symbol,
                name=by_symbol[row.byma_symbol].name,
                ratio=by_symbol[row.byma_symbol].ratio or 0,
                ratio_estimated=by_symbol[row.byma_symbol].ratio_estimated,
                ars_close=row.ars_close,
                ars_turnover=row.ars_close * row.ars_volume,
                us_close=row.us_close,
                implied_ccl=implied[row.byma_symbol],
                gap_to_median=implied[row.byma_symbol] / median - 1 if median else 0,
                mep_close=row.mep_close,
                mep_gap=(
                    row.mep_close * (by_symbol[row.byma_symbol].ratio or 0) / row.us_close - 1
                    if row.mep_close
                    else None
                ),
            )
            for row in rows
        ]
        spreads.sort(key=lambda spread: spread.gap_to_median)
        return SpreadTable(
            trade_date=day,
            median_ccl=median,
            spreads=spreads,
            unpriced=len(mapping) - len(spreads),
        )

    def series(self, table: tuple[str, str], symbol: str, since: pendulum.Date) -> list[_Point]:
        if table[1] not in self.store.tables(table[0]):
            return []
        daily = "resolution = 'D' AND volume > 0 AND " if table == BYMA_CANDLES else ""
        return self.store.rows(
            _Point,
            f"SELECT trade_date, close AS value FROM {warehouse.quote(*table)} "
            f"WHERE {daily}symbol = :symbol AND trade_date >= :since AND close > 0 "
            "ORDER BY trade_date",
            symbol=symbol,
            since=since,
        )

    def compare(self, row: models.CedearMapping, since: pendulum.Date) -> Comparison:
        """Pesos line, dollar line per US share (``D`` x ratio), the US share and implied CCL."""
        ars = self.series(BYMA_CANDLES, row.byma_symbol, since)
        mep = self.series(BYMA_CANDLES, row.byma_symbol + "D", since)
        us = self.series(YAHOO_CANDLES, row.us_symbol, since)
        ratio = row.ratio
        series = [
            CompareSeries(
                key="byma_ars",
                label=f"{row.byma_symbol} on BYMA",
                currency="ARS",
                points=[ComparePoint(trade_date=p.trade_date, value=p.value) for p in ars],
            ),
            CompareSeries(
                key="nyse",
                label=f"{row.us_symbol} in the US",
                currency="USD",
                points=[ComparePoint(trade_date=p.trade_date, value=p.value) for p in us],
            ),
        ]
        if ratio:
            us_by_day = {p.trade_date: p.value for p in us}
            series += [
                CompareSeries(
                    key="byma_usd",
                    label=f"{row.byma_symbol}D x {ratio:g} (per US share)",
                    currency="USD",
                    points=[
                        ComparePoint(trade_date=p.trade_date, value=p.value * ratio) for p in mep
                    ],
                ),
                CompareSeries(
                    key="implied_ccl",
                    label="Implied CCL",
                    currency="ARS/USD",
                    points=[
                        ComparePoint(
                            trade_date=p.trade_date, value=p.value * ratio / us_by_day[p.trade_date]
                        )
                        for p in ars
                        if p.trade_date in us_by_day
                    ],
                ),
            ]
        return Comparison(
            byma_symbol=row.byma_symbol,
            us_symbol=row.us_symbol,
            name=row.name,
            ratio=ratio,
            series=series,
        )
