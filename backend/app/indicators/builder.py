"""Reads traded bars and the benchmark from the warehouse and computes the indicators."""

import logging

import polars as pl

from app import warehouse
from app.indicators import decorrelation, engine

log = logging.getLogger(__name__)

REQUIRED_MARTS = ("daily_returns", "index_daily_returns")


class MissingInputError(RuntimeError):
    """The dbt marts the indicators read from have not been built."""


class IndicatorBuilder:
    def __init__(
        self,
        store: warehouse.Warehouse,
        benchmark: str = "M",
        signals: decorrelation.SignalSettings | None = None,
    ) -> None:
        self.store = store
        self.benchmark = benchmark
        self.signals = signals or decorrelation.SignalSettings()

    def check_inputs(self) -> None:
        missing = set(REQUIRED_MARTS) - self.store.tables("marts")
        if missing:
            raise MissingInputError(
                f"Missing dbt models {sorted(missing)}: run dbt first "
                "(POST /api/transform/run or `make dbt-build`)."
            )

    def bars(self) -> pl.DataFrame:
        """Traded daily bars with the ticker's currency and panel."""
        return self.store.frame(
            f"""
            SELECT bars.symbol, bars.settlement, instruments.currency, instruments.panel,
                   bars.trade_date, bars.open, bars.high, bars.low, bars.close,
                   CAST(bars.volume AS DOUBLE PRECISION) AS volume, bars.turnover,
                   bars.daily_return
            FROM {warehouse.quote("marts", "daily_returns")} AS bars
            LEFT JOIN {warehouse.quote("byma", "instruments")} AS instruments
              ON instruments.symbol = bars.symbol AND instruments.settlement = bars.settlement
            ORDER BY bars.symbol, bars.settlement, bars.trade_date
            """
        )

    def benchmark_levels(self) -> pl.DataFrame:
        """The benchmark chained from its returns, so series breaks (null returns) are skipped."""
        returns = self.store.frame(
            f"""
            SELECT trade_date, daily_return
            FROM {warehouse.quote("marts", "index_daily_returns")}
            WHERE symbol = :symbol
            ORDER BY trade_date
            """,
            symbol=self.benchmark,
        )
        return returns.select(
            "trade_date",
            pl.col("daily_return").fill_null(0.0).log1p().cum_sum().exp().alias("benchmark_level"),
        )

    def build(self) -> pl.DataFrame:
        self.check_inputs()
        bars = self.bars()
        levels = self.benchmark_levels()
        if levels.is_empty():
            log.warning(
                "Benchmark %r has no index data: beta, correlation and relative strength are empty",
                self.benchmark,
            )
        # Merval is quoted in ARS, so only ARS tickers are compared with it.
        comparable = pl.col("currency").fill_null("ARS") == "ARS"
        joined = bars.join(levels, on="trade_date", how="left").with_columns(
            pl.when(comparable).then(pl.col("benchmark_level")).alias("benchmark_level")
        )
        return engine.compute(joined, self.signals)
