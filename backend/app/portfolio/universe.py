"""Selects the tickers the optimizer may hold, by panel, currency and liquidity."""

import polars as pl

from app import warehouse
from app.portfolio import models

CANDLES = ("staging", "stg_byma__candles")
INSTRUMENTS = ("byma", "instruments")


class MissingDataError(RuntimeError):
    """The warehouse lacks the tables or the history the optimizer needs."""


class UniverseSelector:
    def __init__(self, store: warehouse.Warehouse) -> None:
        self.store = store

    def liquidity(self, universe: models.UniverseFilter) -> pl.DataFrame:
        """Per ticker over the last ``lookback_bars`` market days: bars, traded share and
        average daily turnover (zero on days without trades), most liquid first."""
        if CANDLES[1] not in self.store.tables(CANDLES[0]):
            raise MissingDataError(
                "No candles view: load byma-candles and run dbt first (POST /api/transform/run)."
            )
        candles, instruments = warehouse.quote(*CANDLES), warehouse.quote(*INSTRUMENTS)
        return self.store.frame(
            f"""
            WITH market_days AS (
                SELECT trade_date FROM (
                    SELECT DISTINCT trade_date FROM {candles} WHERE resolution = 'D'
                ) AS days
                ORDER BY trade_date DESC
                LIMIT :lookback
            ),
            stats AS (
                SELECT candles.symbol, candles.settlement, COUNT(*) AS bars,
                       CAST(SUM(CASE WHEN candles.traded THEN 1 ELSE 0 END) AS DOUBLE PRECISION)
                           / :lookback AS traded_share,
                       SUM(candles.close * candles.volume) / :lookback AS avg_turnover
                FROM {candles} AS candles
                JOIN market_days ON market_days.trade_date = candles.trade_date
                WHERE candles.resolution = 'D' AND candles.settlement = :settlement
                GROUP BY candles.symbol, candles.settlement
            )
            SELECT stats.symbol, stats.settlement, instruments.currency, instruments.panel,
                   stats.bars, stats.traded_share, stats.avg_turnover
            FROM stats
            LEFT JOIN {instruments} AS instruments
              ON instruments.symbol = stats.symbol AND instruments.settlement = stats.settlement
            ORDER BY stats.avg_turnover DESC, stats.symbol
            """,
            lookback=universe.lookback_bars,
            settlement=universe.settlement,
        )

    def select(self, universe: models.UniverseFilter) -> list[models.UniverseTicker]:
        """Every ticker with its liquidity; ``included`` marks the ones that pass the filter."""
        tickers: list[models.UniverseTicker] = []
        included = 0
        for row in self.liquidity(universe).iter_rows(named=True):
            reason = exclusion_reason(row, universe)
            if reason is None and included >= universe.max_assets:
                reason = f"beyond the {universe.max_assets} most liquid"
            included += reason is None
            tickers.append(
                models.UniverseTicker(
                    symbol=row["symbol"],
                    settlement=row["settlement"],
                    currency=row["currency"],
                    panel=row["panel"],
                    bars=row["bars"],
                    avg_turnover=row["avg_turnover"] or 0.0,
                    traded_share=row["traded_share"] or 0.0,
                    included=reason is None,
                    reason=reason,
                )
            )
        return tickers


def exclusion_reason(row: dict[str, object], universe: models.UniverseFilter) -> str | None:
    currency = row["currency"] or "ARS"
    turnover = row["avg_turnover"]
    traded_share = row["traded_share"]
    if universe.panels and row["panel"] not in universe.panels:
        return f"panel {row['panel'] or 'unknown'}"
    if universe.currencies and currency not in universe.currencies:
        return f"currency {currency}"
    if not isinstance(traded_share, float) or traded_share < universe.min_traded_share:
        return "traded on too few days"
    if not isinstance(turnover, float) or turnover < universe.min_avg_turnover:
        return "turnover below the minimum"
    return None
