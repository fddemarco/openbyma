"""Signal counts: how many decorrelated indicators read positive, neutral and negative.

The ``indicators`` pipeline writes ``analytics.signal_counts`` (counts per bar, horizon and
method) and ``analytics.signal_groups`` (which indicator stands for which group).
"""

import datetime

import fastapi
import pydantic

from app import indicators, models, warehouse

router = fastapi.APIRouter(prefix="/signals", tags=["signals"])

SCHEMA, INDICATORS = "analytics", "indicators"
GROUPS, COUNTS = "signal_groups", "signal_counts"
# Enough history for the rules that scale an oscillator by its own typical size.
HISTORY_BARS = 130
NOT_BUILT = (
    "Signals have not been built yet: run the `indicators` pipeline (after byma-candles and dbt)."
)


class SignalCount(pydantic.BaseModel):
    """The latest bar of one ticker, reduced to its signal counts (total and per horizon)."""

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
    horizons: list[indicators.HorizonCount]


class SignalBreakdown(SignalCount):
    """The counts and every indicator's vote behind them."""

    votes: list[indicators.SignalVote]


class LatestRow(pydantic.BaseModel):
    symbol: str
    settlement: str
    currency: str | None
    panel: str | None
    trade_date: datetime.date
    close: float
    daily_return: float | None
    horizon: int
    positive: int
    neutral: int
    negative: int


def require_tables(store: warehouse.Warehouse) -> None:
    if not {INDICATORS, GROUPS, COUNTS} <= store.tables(SCHEMA):
        raise fastapi.HTTPException(404, NOT_BUILT)


def read_groups(
    store: warehouse.Warehouse, method: indicators.SignalMethod
) -> list[indicators.SignalGroup]:
    return store.rows(
        indicators.SignalGroup,
        f"""
        SELECT * FROM {warehouse.quote(SCHEMA, GROUPS)} WHERE method = :method
        ORDER BY "group", representative DESC, indicator
        """,
        method=method.value,
    )


def summarize(rows: list[LatestRow]) -> list[SignalCount]:
    """Rows of one ticker per horizon, folded into one ``SignalCount`` per ticker."""
    tickers: dict[tuple[str, str], SignalCount] = {}
    for row in rows:
        horizon = indicators.HorizonCount(
            horizon=row.horizon, positive=row.positive, neutral=row.neutral, negative=row.negative
        )
        current = tickers.get((row.symbol, row.settlement))
        if current is None:
            tickers[(row.symbol, row.settlement)] = SignalCount.model_validate(
                row.model_dump() | {"horizons": [horizon]}
            )
            continue
        current.positive += row.positive
        current.neutral += row.neutral
        current.negative += row.negative
        current.horizons.append(horizon)
    return list(tickers.values())


@router.get("/groups")
def groups(
    method: indicators.SignalMethod = indicators.SignalMethod.standard,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[indicators.SignalGroup]:
    """Every voting indicator with its grain and group; representatives are counted."""
    require_tables(store)
    return read_groups(store, method)


@router.get("")
def latest(
    method: indicators.SignalMethod = indicators.SignalMethod.standard,
    panel: str | None = None,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> list[SignalCount]:
    """The counts on every ticker's latest bar, most positive on balance first."""
    require_tables(store)
    filters: dict[str, object] = {"panel": panel} if panel else {}
    panel_filter = "AND bars.panel = :panel" if panel else ""
    rows = store.rows(
        LatestRow,
        f"""
        WITH ranked AS (
            SELECT symbol, settlement, currency, panel, trade_date, close, daily_return,
                   avg_turnover_20,
                   ROW_NUMBER() OVER (
                       PARTITION BY symbol, settlement ORDER BY trade_date DESC
                   ) AS bar_rank
            FROM {warehouse.quote(SCHEMA, INDICATORS)}
        ), totals AS (
            SELECT symbol, settlement, trade_date,
                   SUM(positive) - SUM(negative) AS balance
            FROM {warehouse.quote(SCHEMA, COUNTS)}
            WHERE method = :method
            GROUP BY symbol, settlement, trade_date
        )
        SELECT bars.symbol, bars.settlement, bars.currency, bars.panel, bars.trade_date,
               bars.close, bars.daily_return, counts.horizon, counts.positive,
               counts.neutral, counts.negative
        FROM ranked AS bars
        JOIN {warehouse.quote(SCHEMA, COUNTS)} AS counts
          ON counts.symbol = bars.symbol AND counts.settlement = bars.settlement
         AND counts.trade_date = bars.trade_date AND counts.method = :method
        JOIN totals
          ON totals.symbol = bars.symbol AND totals.settlement = bars.settlement
         AND totals.trade_date = bars.trade_date
        WHERE bars.bar_rank = 1 {panel_filter}
        ORDER BY totals.balance DESC, bars.avg_turnover_20 DESC NULLS LAST, bars.symbol,
                 counts.horizon
        """,
        method=method.value,
        **filters,
    )
    return summarize(rows)


@router.get("/{symbol}")
def breakdown(
    symbol: str,
    settlement: str = "24HS",
    as_of: datetime.date | None = None,
    method: indicators.SignalMethod = indicators.SignalMethod.standard,
    store: warehouse.Warehouse = fastapi.Depends(warehouse.get_warehouse),
) -> SignalBreakdown:
    """The counts on the latest bar up to ``as_of``, with each indicator's vote and inputs."""
    require_tables(store)
    bounds = {"as_of": as_of} if as_of else {}
    as_of_filter = "AND trade_date <= :as_of" if as_of else ""
    history = store.frame(
        f"""
        SELECT * FROM (
            SELECT * FROM {warehouse.quote(SCHEMA, INDICATORS)}
            WHERE symbol = :symbol AND settlement = :settlement {as_of_filter}
            ORDER BY trade_date DESC
            LIMIT :count
        ) AS recent
        ORDER BY trade_date
        """,
        symbol=symbol,
        settlement=settlement,
        count=HISTORY_BARS,
        **bounds,
    )
    if history.is_empty():
        raise fastapi.HTTPException(404, f"No signals for {symbol} {settlement}")
    members = read_groups(store, method)
    rules = {rule.key: rule for rule in indicators.RULES}
    known = [member for member in members if member.indicator in rules]
    significance = known[0].significance if known else indicators.SIGNIFICANCE
    table = indicators.vote_table(
        history, method, significance, [rules[member.indicator] for member in known]
    )
    row = history.row(-1, named=True)
    votes = [
        indicators.SignalVote.model_validate(
            member.model_dump()
            | {
                "vote": table[member.indicator][-1],
                "values": {name: row.get(name) for name in member.columns},
            }
        )
        for member in known
    ]
    horizons = sorted({member.horizon for member in known})
    counted = [vote for vote in votes if vote.representative]
    per_horizon = [
        indicators.HorizonCount(
            horizon=horizon,
            positive=sum(vote.vote == 1 for vote in counted if vote.horizon == horizon),
            neutral=sum(vote.vote == 0 for vote in counted if vote.horizon == horizon),
            negative=sum(vote.vote == -1 for vote in counted if vote.horizon == horizon),
        )
        for horizon in horizons
    ]
    return SignalBreakdown(
        symbol=symbol,
        settlement=settlement,
        currency=row["currency"],
        panel=row["panel"],
        trade_date=row["trade_date"],
        close=row["close"],
        daily_return=row["daily_return"],
        positive=sum(entry.positive for entry in per_horizon),
        neutral=sum(entry.neutral for entry in per_horizon),
        negative=sum(entry.negative for entry in per_horizon),
        horizons=per_horizon,
        votes=votes,
    )
