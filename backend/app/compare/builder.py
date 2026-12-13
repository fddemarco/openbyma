"""Reads prices and indicators of several tickers from the warehouse and lines them up."""

import datetime
import itertools
from collections.abc import Mapping, Sequence

import pendulum
import polars as pl

from app import indicators, market, warehouse
from app.compare import fundamentals, models, pair

MAX_SYMBOLS = 6
DEFAULT_WINDOW = 60
# Columns whose values carry a price, volume or money unit: one ticker's MACD in pesos
# can't share an axis with another's.
UNIT_COLUMNS = frozenset(
    {
        "macd",
        "macd_signal",
        "macd_hist",
        "atr_14",
        "obv",
        "ad_line",
        "avg_turnover_20",
        "force_index_13",
        "eom_14",
        "amihud_20",
    }
)
UNCOMPARABLE_KINDS = frozenset({indicators.Kind.overlay, indicators.Kind.label})
COMPARABLE_COLUMNS = [
    info.column
    for info in indicators.CATALOG
    if info.kind not in UNCOMPARABLE_KINDS and info.column not in UNIT_COLUMNS
]
BARS = ("marts", "daily_returns")
RATES = ("marts", "dollar_rates")
INSTRUMENTS = ("byma", "instruments")
INDICATORS = ("analytics", "indicators")


class UnknownColumnError(ValueError):
    """The indicator column does not exist or has a unit that can't share a chart."""


def placeholders(symbols: Sequence[str]) -> tuple[str, dict[str, object]]:
    """``:symbol_0, :symbol_1, ...`` and the params that fill them."""
    names = [f"symbol_{index}" for index in range(len(symbols))]
    return ", ".join(f":{name}" for name in names), dict(zip(names, symbols, strict=True))


def rebased(frame: pl.DataFrame, start: pendulum.Date) -> list[models.TickerLine]:
    """Each ticker's closes from ``start`` on, as 100 x close / first close."""
    lines: list[models.TickerLine] = []
    for (symbol,), group in frame.filter(pl.col("trade_date") >= start).group_by(
        "symbol", maintain_order=True
    ):
        base = group["close"][0]
        lines.append(
            models.TickerLine(
                symbol=str(symbol),
                points=[
                    models.LinePoint(trade_date=row["trade_date"], value=row["close"] / base * 100)
                    for row in group.iter_rows(named=True)
                ],
            )
        )
    return lines


def paired(frame: pl.DataFrame, first: str, second: str) -> pl.DataFrame:
    """``trade_date``, ``first``, ``second``: closes on the days both tickers traded."""
    left = frame.filter(pl.col("symbol") == first).select(
        "trade_date", pl.col("close").alias("first")
    )
    right = frame.filter(pl.col("symbol") == second).select(
        "trade_date", pl.col("close").alias("second")
    )
    return left.join(right, on="trade_date", how="inner").sort("trade_date")


def correlation(frame: pl.DataFrame, first: str, second: str) -> models.CorrelationCell:
    """Correlation of returns between consecutive days both tickers traded."""
    returns = (
        paired(frame, first, second)
        .select(pl.col("first").pct_change(), pl.col("second").pct_change())
        .drop_nulls()
    )
    value = returns.select(pl.corr("first", "second")).item() if returns.height >= 3 else None
    return models.CorrelationCell(
        first=first,
        second=second,
        correlation=pair.finite_or_none(value),
        observations=returns.height,
    )


class CompareBuilder:
    def __init__(self, store: warehouse.Warehouse) -> None:
        self.store = store

    def has(self, schema: str, table: str) -> bool:
        return table in self.store.tables(schema)

    def has_mep(self, since: pendulum.Date) -> bool:
        """Whether any day since ``since`` has a MEP rate to convert with."""
        if not self.has(*RATES):
            return False
        frame = self.store.frame(
            f"SELECT count(*) AS days FROM {warehouse.quote(*RATES)} "
            "WHERE trade_date >= :since AND mep IS NOT NULL",
            since=since,
        )
        return bool(frame["days"][0])

    def closes(
        self,
        symbols: Sequence[str],
        settlement: str,
        since: pendulum.Date,
        currency: models.PriceCurrency,
    ) -> pl.DataFrame:
        """``symbol``, ``trade_date``, ``close`` in ``currency`` on the days each traded.

        A line not quoted in pesos (the ``D`` and ``C`` dollar lines) is taken as dollars;
        conversions use the MEP of the day, and a day without one is left out.
        """
        empty = pl.DataFrame(
            schema={"symbol": pl.String, "trade_date": pl.Date, "close": pl.Float64}
        )
        if not symbols or not self.has(*BARS):
            return empty
        has_instruments = self.has(*INSTRUMENTS)
        has_rates = self.has(*RATES)
        line_currency = "COALESCE(instruments.currency, 'ARS')" if has_instruments else "'ARS'"
        mep = "rates.mep" if has_rates else "CAST(NULL AS DOUBLE PRECISION)"
        value = (
            f"CASE WHEN {line_currency} = 'ARS' THEN bars.close ELSE bars.close * {mep} END"
            if currency is models.PriceCurrency.ars
            else f"CASE WHEN {line_currency} = 'ARS' THEN bars.close / {mep} ELSE bars.close END"
        )
        instrument_join = (
            f"""LEFT JOIN {warehouse.quote(*INSTRUMENTS)} AS instruments
              ON instruments.symbol = bars.symbol AND instruments.settlement = bars.settlement"""
            if has_instruments
            else ""
        )
        rates_join = (
            f"LEFT JOIN {warehouse.quote(*RATES)} AS rates ON rates.trade_date = bars.trade_date"
            if has_rates
            else ""
        )
        names, params = placeholders(symbols)
        frame = self.store.frame(
            f"""
            SELECT symbol, trade_date, close FROM (
                SELECT bars.symbol, bars.trade_date, {value} AS close
                FROM {warehouse.quote(*BARS)} AS bars
                {instrument_join}
                {rates_join}
                WHERE bars.settlement = :settlement AND bars.symbol IN ({names})
                  AND bars.trade_date >= :since
            ) AS converted
            WHERE close > 0
            ORDER BY symbol, trade_date
            """,
            settlement=settlement,
            since=since,
            **params,
        )
        return frame if frame.height else empty

    def latest(self, symbols: Sequence[str], settlement: str) -> list[indicators.IndicatorBar]:
        if not symbols or not self.has(*INDICATORS):
            return []
        names, params = placeholders(symbols)
        rows = self.store.rows(
            indicators.IndicatorBar,
            f"""
            SELECT * FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY symbol ORDER BY trade_date DESC
                ) AS bar_rank
                FROM {warehouse.quote(*INDICATORS)}
                WHERE settlement = :settlement AND symbol IN ({names})
            ) AS ranked
            WHERE bar_rank = 1
            """,
            settlement=settlement,
            **params,
        )
        order = {symbol: index for index, symbol in enumerate(symbols)}
        return sorted(rows, key=lambda row: order[row.symbol])

    def compare(
        self,
        symbols: Sequence[str],
        settlement: str,
        since: pendulum.Date,
        currency: models.PriceCurrency,
        cedears: Mapping[str, str],
    ) -> models.TickerComparison:
        frame = self.closes(symbols, settlement, since, currency)
        found = [symbol for symbol in symbols if symbol in set(frame["symbol"].to_list())]
        firsts = frame.group_by("symbol").agg(pl.col("trade_date").min())["trade_date"]
        latest_first = firsts.max() if len(firsts) else None
        start = market.as_date(latest_first) if isinstance(latest_first, datetime.date) else None
        reader = fundamentals.FundamentalsReader(self.store)
        return models.TickerComparison(
            symbols=list(symbols),
            settlement=settlement,
            currency=currency,
            start=start,
            prices=sorted(
                rebased(frame, start) if start else [], key=lambda line: found.index(line.symbol)
            ),
            latest=self.latest(found, settlement),
            correlations=[
                correlation(frame, first, second)
                for first, second in itertools.combinations(found, 2)
            ],
            fundamental_metrics=fundamentals.METRICS,
            fundamentals=reader.latest(symbols, cedears),
            comparable_columns=COMPARABLE_COLUMNS,
            missing=[symbol for symbol in symbols if symbol not in found],
            usd_unavailable=currency is models.PriceCurrency.usd and not self.has_mep(since),
        )

    def indicator(
        self, symbols: Sequence[str], settlement: str, since: pendulum.Date, column: str
    ) -> models.IndicatorLines:
        if column not in COMPARABLE_COLUMNS:
            raise UnknownColumnError(column)
        if not symbols or not self.has(*INDICATORS):
            return models.IndicatorLines(column=column, lines=[])
        names, params = placeholders(symbols)
        frame = self.store.frame(
            f"""
            SELECT symbol, trade_date, {warehouse.quote(column)} AS value
            FROM {warehouse.quote(*INDICATORS)}
            WHERE settlement = :settlement AND symbol IN ({names}) AND trade_date >= :since
              AND {warehouse.quote(column)} IS NOT NULL
            ORDER BY symbol, trade_date
            """,
            settlement=settlement,
            since=since,
            **params,
        )
        by_symbol = {
            str(symbol): [
                models.LinePoint(trade_date=row["trade_date"], value=row["value"])
                for row in group.iter_rows(named=True)
            ]
            for (symbol,), group in frame.group_by("symbol", maintain_order=True)
        }
        return models.IndicatorLines(
            column=column,
            lines=[
                models.TickerLine(symbol=symbol, points=by_symbol[symbol])
                for symbol in symbols
                if symbol in by_symbol
            ],
        )

    def pair(
        self,
        first: str,
        second: str,
        settlement: str,
        since: pendulum.Date,
        currency: models.PriceCurrency,
        window: int,
    ) -> models.PairAnalysis:
        frame = self.closes([first, second], settlement, since, currency)
        stats, points = pair.analyse(paired(frame, first, second), window)
        return models.PairAnalysis(
            first=first,
            second=second,
            settlement=settlement,
            currency=currency,
            window=window,
            stats=stats,
            points=points,
        )
