"""Indicators per ticker, built by the ``indicators`` pipeline into ``analytics.indicators``."""

import datetime

import fastapi
import pydantic

from app import indicators, models, targets, warehouse

router = fastapi.APIRouter(prefix="/indicators", tags=["indicators"])

SCHEMA, TABLE = "analytics", "indicators"
MAX_HORIZON = 64
NOT_BUILT = (
    "Indicators have not been built yet: run the `indicators` pipeline "
    "(after byma-candles and dbt)."
)


class TickerIndicators(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    symbol: str
    settlement: str
    currency: str | None
    panel: str | None
    has_indicators: bool = pydantic.Field(
        description="False: the indicators pipeline has not covered this ticker yet, so the "
        "bars are the traded candles alone and every indicator column is empty"
    )
    bars: list[indicators.IndicatorBar]


def require_table(store: warehouse.Warehouse) -> str:
    if TABLE not in store.tables(SCHEMA):
        raise fastapi.HTTPException(404, NOT_BUILT)
    return warehouse.quote(SCHEMA, TABLE)


@router.get("/catalog")
def catalog() -> list[indicators.IndicatorInfo]:
    return indicators.CATALOG


@router.get("")
def latest(
    panel: str | None = None,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[indicators.IndicatorBar]:
    """The latest bar of every ticker, most liquid first (20-bar average turnover)."""
    table = require_table(store)
    filters: dict[str, object] = {"panel": panel} if panel else {}
    panel_filter = "AND panel = :panel" if panel else ""
    return store.rows(
        indicators.IndicatorBar,
        f"""
        SELECT * FROM (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY symbol, settlement ORDER BY trade_date DESC
            ) AS bar_rank
            FROM {table}
        ) AS ranked
        WHERE bar_rank = 1 {panel_filter}
        ORDER BY avg_turnover_20 DESC NULLS LAST, symbol
        """,
        **filters,
    )


@router.get("/{symbol}")
def ticker(
    symbol: str,
    settlement: str = "24HS",
    start: datetime.date | None = None,
    end: datetime.date | None = None,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> TickerIndicators:
    """Every bar of one ticker with its indicators.

    A ticker the ``indicators`` pipeline has not reached yet (a CEDEAR added by the last
    sync, say) gets its traded candles from ``marts.daily_returns`` with empty indicators.
    """
    bounds = {name: value for name, value in (("start", start), ("end", end)) if value}
    built = TABLE in store.tables(SCHEMA)
    bars = (
        store.rows(
            indicators.IndicatorBar,
            f"""
            SELECT * FROM {warehouse.quote(SCHEMA, TABLE)}
            WHERE symbol = :symbol AND settlement = :settlement {date_filter(bounds, "trade_date")}
            ORDER BY trade_date
            """,
            symbol=symbol,
            settlement=settlement,
            **bounds,
        )
        if built
        else []
    )
    has_indicators = bool(bars)
    if not bars:
        bars = candles_only(store, symbol, settlement, bounds)
    if not bars:
        if not built:
            raise fastapi.HTTPException(404, NOT_BUILT)
        raise fastapi.HTTPException(404, f"No indicators for {symbol} {settlement}")
    latest_bar = bars[-1]
    return TickerIndicators(
        symbol=symbol,
        settlement=settlement,
        currency=latest_bar.currency,
        panel=latest_bar.panel,
        has_indicators=has_indicators,
        bars=bars,
    )


def date_filter(bounds: dict[str, datetime.date], column: str) -> str:
    """``AND`` clauses for the ``start`` / ``end`` named params present in ``bounds``."""
    return " ".join(f"AND {column} {'>=' if name == 'start' else '<='} :{name}" for name in bounds)


def candles_only(
    store: warehouse.Warehouse,
    symbol: str,
    settlement: str,
    bounds: dict[str, datetime.date],
) -> list[indicators.IndicatorBar]:
    """Traded bars from the dbt mart, without indicators (empty when dbt has not run)."""
    if "daily_returns" not in store.tables("marts"):
        return []
    has_instruments = "instruments" in store.tables("byma")
    instrument_columns = (
        "instruments.currency, instruments.panel"
        if has_instruments
        else "NULL AS currency, NULL AS panel"
    )
    instrument_join = (
        f"""LEFT JOIN {warehouse.quote("byma", "instruments")} AS instruments
          ON instruments.symbol = bars.symbol AND instruments.settlement = bars.settlement"""
        if has_instruments
        else ""
    )
    return store.rows(
        indicators.IndicatorBar,
        f"""
        SELECT bars.symbol, bars.settlement, {instrument_columns},
               bars.trade_date, bars.open, bars.high, bars.low, bars.close,
               CAST(bars.volume AS DOUBLE PRECISION) AS volume, bars.turnover,
               bars.daily_return
        FROM {warehouse.quote("marts", "daily_returns")} AS bars
        {instrument_join}
        WHERE bars.symbol = :symbol AND bars.settlement = :settlement
          {date_filter(bounds, "bars.trade_date")}
        ORDER BY bars.trade_date
        """,
        symbol=symbol,
        settlement=settlement,
        **bounds,
    )


@router.get("/{symbol}/targets")
def ticker_targets(
    symbol: str,
    settlement: str = "24HS",
    as_of: datetime.date | None = None,
    method: targets.Method = targets.Method.volatility,
    confidence: float = fastapi.Query(0.8, gt=0, lt=1),
    horizons: list[int] = fastapi.Query(list(targets.DEFAULT_HORIZONS)),
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> targets.TargetSet:
    """Buy and sell targets ``horizons`` bars after ``as_of`` (default: the latest bar).

    For a past ``as_of`` each target also carries the close that was realized.
    """
    if any(horizon < 1 or horizon > MAX_HORIZON for horizon in horizons):
        raise fastapi.HTTPException(422, f"Horizons must be between 1 and {MAX_HORIZON} bars")
    table = require_table(store)
    bounds = {"as_of": as_of} if as_of else {}
    as_of_filter = "AND trade_date <= :as_of" if as_of else ""
    analysed = store.rows(
        indicators.IndicatorBar,
        f"""
        SELECT * FROM {table}
        WHERE symbol = :symbol AND settlement = :settlement {as_of_filter}
        ORDER BY trade_date DESC
        LIMIT 1
        """,
        symbol=symbol,
        settlement=settlement,
        **bounds,
    )
    if not analysed:
        raise fastapi.HTTPException(404, f"No indicators for {symbol} {settlement}")
    bar = analysed[0]
    later = store.rows(
        indicators.IndicatorBar,
        f"""
        SELECT * FROM {table}
        WHERE symbol = :symbol AND settlement = :settlement AND trade_date > :analysed
        ORDER BY trade_date
        LIMIT :count
        """,
        symbol=symbol,
        settlement=settlement,
        analysed=bar.trade_date,
        count=max(horizons),
    )
    return targets.plan(bar, later, method, confidence, horizons)
