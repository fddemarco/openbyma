"""Signal counts: how many decorrelated indicators read positive, neutral and negative.

``analytics.indicators`` carries the counts on every bar and ``analytics.signal_groups``
says which indicator stands for which group (both written by the ``indicators`` pipeline).
"""

import datetime

import fastapi
import polars as pl
import pydantic

from app import indicators, models, warehouse

router = fastapi.APIRouter(prefix="/signals", tags=["signals"])

SCHEMA, INDICATORS, GROUPS = "analytics", "indicators", "signal_groups"
NOT_BUILT = (
    "Signals have not been built yet: run the `indicators` pipeline (after byma-candles and dbt)."
)


class SignalCount(pydantic.BaseModel):
    """The latest bar of one ticker, reduced to its signal counts."""

    model_config = models.READ_CONFIG

    symbol: str
    settlement: str
    currency: str | None
    panel: str | None
    trade_date: datetime.date
    close: float
    daily_return: float | None
    positive: int
    neutral: int
    negative: int


class HorizonCount(pydantic.BaseModel):
    """The counted votes of one horizon (they add up to the ticker's counts)."""

    model_config = models.READ_CONFIG

    horizon: indicators.Horizon
    positive: int
    neutral: int
    negative: int


class SignalBreakdown(SignalCount):
    """The counts, split by horizon, and every indicator's vote behind them."""

    horizons: list[HorizonCount]
    votes: list[indicators.SignalVote]


def require_tables(store: warehouse.Warehouse) -> tuple[str, str]:
    if not {INDICATORS, GROUPS} <= store.tables(SCHEMA):
        raise fastapi.HTTPException(404, NOT_BUILT)
    return warehouse.quote(SCHEMA, INDICATORS), warehouse.quote(SCHEMA, GROUPS)


COUNT_COLUMNS = """
    symbol, settlement, currency, panel, trade_date, close, daily_return,
    COALESCE(signals_positive, 0) AS positive,
    COALESCE(signals_neutral, 0) AS neutral,
    COALESCE(signals_negative, 0) AS negative
"""


@router.get("/groups")
def groups(
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[indicators.SignalGroup]:
    """Every voting indicator with its group; representatives are the ones counted."""
    _, table = require_tables(store)
    return store.rows(
        indicators.SignalGroup,
        f'SELECT * FROM {table} ORDER BY "group", representative DESC, indicator',
    )


@router.get("")
def latest(
    panel: str | None = None,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[SignalCount]:
    """The counts on every ticker's latest bar, most positive on balance first."""
    table, _ = require_tables(store)
    filters: dict[str, object] = {"panel": panel} if panel else {}
    panel_filter = "AND panel = :panel" if panel else ""
    return store.rows(
        SignalCount,
        f"""
        SELECT {COUNT_COLUMNS} FROM (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY symbol, settlement ORDER BY trade_date DESC
            ) AS bar_rank
            FROM {table}
        ) AS ranked
        WHERE bar_rank = 1 {panel_filter}
        ORDER BY COALESCE(signals_positive, 0) - COALESCE(signals_negative, 0) DESC,
                 avg_turnover_20 DESC NULLS LAST, symbol
        """,
        **filters,
    )


@router.get("/{symbol}")
def breakdown(
    symbol: str,
    settlement: str = "24HS",
    as_of: datetime.date | None = None,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> SignalBreakdown:
    """The counts on the latest bar up to ``as_of``, with each indicator's vote and inputs."""
    table, groups_table = require_tables(store)
    bounds = {"as_of": as_of} if as_of else {}
    as_of_filter = "AND trade_date <= :as_of" if as_of else ""
    bar = store.frame(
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
    if bar.is_empty():
        raise fastapi.HTTPException(404, f"No signals for {symbol} {settlement}")
    members = store.rows(
        indicators.SignalGroup,
        f'SELECT * FROM {groups_table} ORDER BY "group", representative DESC, indicator',
    )
    votes = cast_votes(bar, members)
    return SignalBreakdown.model_validate(
        counts(bar) | {"horizons": by_horizon(votes), "votes": votes},
    )


def counts(bar: pl.DataFrame) -> dict[str, object]:
    row = bar.row(0, named=True)
    return {
        name: row[name]
        for name in (
            "symbol",
            "settlement",
            "currency",
            "panel",
            "trade_date",
            "close",
            "daily_return",
        )
    } | {
        "positive": row["signals_positive"] or 0,
        "neutral": row["signals_neutral"] or 0,
        "negative": row["signals_negative"] or 0,
    }


def cast_votes(
    bar: pl.DataFrame, members: list[indicators.SignalGroup]
) -> list[indicators.SignalVote]:
    """Each member's vote on ``bar``; rules unknown to this version are left out."""
    rules = {rule.key: rule for rule in indicators.RULES}
    known = [member for member in members if member.indicator in rules]
    table = indicators.vote_table(bar, [rules[member.indicator] for member in known])
    row = bar.row(0, named=True)
    return [
        indicators.SignalVote.model_validate(
            member.model_dump()
            | {
                "vote": table[member.indicator][0],
                "values": {column: row.get(column) for column in member.columns},
            }
        )
        for member in known
    ]


def by_horizon(votes: list[indicators.SignalVote]) -> list[HorizonCount]:
    counted = [vote for vote in votes if vote.representative]
    return [
        HorizonCount(
            horizon=horizon,
            positive=sum(vote.vote == 1 for vote in mine),
            neutral=sum(vote.vote == 0 for vote in mine),
            negative=sum(vote.vote == -1 for vote in mine),
        )
        for horizon in indicators.Horizon
        if (mine := [vote for vote in counted if vote.horizon == horizon])
    ]
