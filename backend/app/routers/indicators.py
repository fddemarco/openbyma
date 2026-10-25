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
    table = require_table(store)
    bounds = {name: value for name, value in (("start", start), ("end", end)) if value}
    date_filter = " ".join(
        f"AND trade_date {'>=' if name == 'start' else '<='} :{name}" for name in bounds
    )
    bars = store.rows(
        indicators.IndicatorBar,
        f"""
        SELECT * FROM {table}
        WHERE symbol = :symbol AND settlement = :settlement {date_filter}
        ORDER BY trade_date
        """,
        symbol=symbol,
        settlement=settlement,
        **bounds,
    )
    if not bars:
        raise fastapi.HTTPException(404, f"No indicators for {symbol} {settlement}")
    latest_bar = bars[-1]
    return TickerIndicators(
        symbol=symbol,
        settlement=settlement,
        currency=latest_bar.currency,
        panel=latest_bar.panel,
        bars=bars,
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
