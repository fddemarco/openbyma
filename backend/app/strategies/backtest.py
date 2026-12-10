"""Replay a strategy on past Yahoo prices: what would have happened since a start date.

Daily closes adjusted for dividends and splits, in dollars; cash earns nothing. Trades
happen at the close of the first trading day of a month, when a rule calls for them.
Rules that need history (trend, momentum, risk-based weights, volatility target) read
the days before the start, never after the decision day. A strategy that can't be
replayed (no holdings, no prices, too little history) gets a result with status
``no_result`` and the reason, never an error.
"""

import dataclasses
import datetime
import logging
import math
from collections.abc import Mapping, Sequence
from typing import Literal

import numpy as np
import numpy.typing as npt
import pendulum
import pydantic

from app import models, warehouse
from app.strategies import spec, stats, weights

log = logging.getLogger(__name__)

MIN_DAYS = 60
MAX_POINTS = 400
YAHOO = ("yahoo", "candles")


class CurvePoint(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    trade_date: datetime.date
    value: float = pydantic.Field(description="Growth of 1 dollar invested at the start")


class StrategyBacktest(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str
    name: str
    status: Literal["ok", "no_result"]
    reason: str | None = None
    start: datetime.date | None = None
    end: datetime.date | None = None
    weights: list[spec.AssetWeight] = pydantic.Field(
        default_factory=list, description="Target weights at the start"
    )
    excluded: list[str] = pydantic.Field(
        default_factory=list, description="Assets left out, with the reason"
    )
    metrics: stats.BacktestMetrics | None = None
    relative: stats.Relative | None = pydantic.Field(
        None, description="Against the benchmark, when it has prices"
    )
    confidence: stats.Confidence | None = pydantic.Field(
        None, description="Sharpe ratio adjusted for luck and the variants tried"
    )
    uncertainty: stats.Uncertainty | None = pydantic.Field(
        None, description="Bootstrap ranges (detail pages only)"
    )
    equity: list[CurvePoint] = pydantic.Field(default_factory=list)
    drawdown: list[CurvePoint] = pydantic.Field(
        default_factory=list, description="Fall from the previous high (detail pages only)"
    )
    monthly: list[stats.PeriodReturn] = pydantic.Field(
        default_factory=list, description="Return of each month (detail pages only)"
    )


@dataclasses.dataclass
class Targets:
    """Starting weights: asset symbol -> weight, CASH included."""

    weights: dict[str, float]
    excluded: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Prices:
    """Closes of every asset on the days all of them have one, including ``first`` days of
    history before the replay starts."""

    dates: list[pendulum.Date]
    symbols: list[str]
    closes: npt.NDArray[np.float64]  # days x symbols
    first: int


@dataclasses.dataclass
class Curve:
    """A replay day by day: value of 1 dollar invested on ``dates[0]``."""

    dates: list[pendulum.Date]
    equity: npt.NDArray[np.float64]
    rebalances: int = 0
    traded: float = 0.0
    costs: float = 0.0

    def daily(self) -> npt.NDArray[np.float64]:
        return stats.returns_of(self.equity)

    def metrics(self) -> stats.BacktestMetrics:
        return stats.metrics_of(self.equity, self.dates, self.rebalances, self.traded, self.costs)


def sample(points: Sequence[float], dates: Sequence[pendulum.Date]) -> list[CurvePoint]:
    """At most ``MAX_POINTS`` points, always keeping the last."""
    step = max(1, math.ceil(len(points) / MAX_POINTS))
    indexes = [*range(0, len(points) - 1, step), len(points) - 1]
    return [CurvePoint(trade_date=dates[index], value=float(points[index])) for index in indexes]


def fill(result: StrategyBacktest, curve: Curve, detail: bool) -> StrategyBacktest:
    result.status = "ok"
    result.start = curve.dates[0]
    result.end = curve.dates[-1]
    result.metrics = curve.metrics()
    result.equity = sample(curve.equity.tolist(), curve.dates)
    if detail:
        result.drawdown = sample(stats.drawdown_curve(curve.equity).tolist(), curve.dates)
        result.monthly = stats.monthly_returns(curve.equity, curve.dates)
    return result


class Backtester:
    def __init__(self, store: warehouse.Warehouse, today: pendulum.Date) -> None:
        self.store = store
        self.today = today

    def price_column(self) -> str:
        frame = self.store.frame(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = :schema AND table_name = :table AND column_name = 'adj_close'",
            schema=YAHOO[0],
            table=YAHOO[1],
        )
        return "coalesce(adj_close, close)" if frame.height else "close"

    def prices(
        self, symbols: Sequence[str], since: pendulum.Date, lookback: int = 0
    ) -> Prices | None:
        if not symbols or YAHOO[1] not in self.store.tables(YAHOO[0]):
            return None
        lead = math.ceil(lookback * 1.6) + 10
        placeholders = ", ".join(f":symbol_{i}" for i in range(len(symbols)))
        frame = self.store.frame(
            f"SELECT symbol, trade_date, {self.price_column()} AS price "
            f"FROM {warehouse.quote(*YAHOO)} "
            f"WHERE close > 0 AND trade_date >= :since AND trade_date <= :today "
            f"AND symbol IN ({placeholders})",
            since=since.subtract(days=lead),
            today=self.today,
            **{f"symbol_{i}": symbol for i, symbol in enumerate(symbols)},
        )
        if frame.is_empty():
            return None
        wide = (
            frame.pivot(on="symbol", index="trade_date", values="price")
            .sort("trade_date")
            .fill_null(strategy="forward")
        )
        found = [symbol for symbol in symbols if symbol in wide.columns]
        if not found:
            return None
        closes = wide.select(found).to_numpy().astype(np.float64)
        complete = ~np.isnan(closes).any(axis=1)
        dates = [
            pendulum.Date(day.year, day.month, day.day)
            for day, kept in zip(wide["trade_date"].to_list(), complete, strict=True)
            if kept
        ]
        closes = closes[complete]
        first = next((index for index, day in enumerate(dates) if day >= since), len(dates))
        return Prices(dates=dates, symbols=found, closes=closes, first=first)

    def run(
        self,
        strategy: spec.InvestmentStrategy,
        targets: Targets,
        years: int,
        detail: bool = False,
    ) -> StrategyBacktest:
        result, curve = self.replay(strategy, targets, self.today.subtract(years=years))
        return fill(result, curve, detail) if curve else result

    def replay(
        self,
        strategy: spec.InvestmentStrategy,
        targets: Targets,
        since: pendulum.Date,
        min_days: int = MIN_DAYS,
    ) -> tuple[StrategyBacktest, Curve | None]:
        """The result without metrics, and the day-by-day curve when there is one."""
        result = StrategyBacktest(
            key=strategy.key,
            name=strategy.name,
            status="no_result",
            excluded=list(targets.excluded),
        )
        total = sum(targets.weights.values())
        if total <= 0:
            result.reason = (
                "No holdings with a dollar price history: add CEDEARs, US stocks or cash on "
                "the Holdings page."
                if strategy.universe is spec.Universe.holdings
                else "The strategy has no weight on any asset."
            )
            return result, None
        assets = [symbol for symbol in targets.weights if symbol != spec.CASH]
        prices = self.prices(assets, since, weights.lookback_days(strategy))
        priced = set(prices.symbols) if prices else set()
        missing = [symbol for symbol in assets if symbol not in priced]
        result.excluded += [f"{symbol}: no Yahoo prices loaded" for symbol in missing]
        if prices is None or (assets and not priced):
            result.reason = "None of the assets has Yahoo prices loaded."
            return result, None
        kept_total = sum(
            weight for symbol, weight in targets.weights.items() if symbol not in missing
        )
        base = np.array([targets.weights[symbol] / kept_total for symbol in prices.symbols])
        cash = targets.weights.get(spec.CASH, 0) / kept_total
        return self.replay_prices(strategy, prices, base, cash, since, result, min_days)

    def replay_curves(
        self,
        strategy: spec.InvestmentStrategy,
        curves: Mapping[str, Curve],
        shares: Mapping[str, float],
        since: pendulum.Date,
        result: StrategyBacktest,
    ) -> tuple[StrategyBacktest, Curve | None]:
        """A blend: each component's curve is traded like the price of one fund."""
        common = sorted(set.intersection(*(set(curve.dates) for curve in curves.values())))
        keys = list(curves)
        positions = {
            key: {day: index for index, day in enumerate(curve.dates)}
            for key, curve in curves.items()
        }
        closes = np.array(
            [[curves[key].equity[positions[key][day]] for key in keys] for day in common],
            dtype=np.float64,
        ).reshape(len(common), len(keys))
        prices = Prices(dates=common, symbols=keys, closes=closes, first=0)
        total = sum(shares[key] for key in keys)
        base = np.array([shares[key] / total for key in keys])
        return self.replay_prices(strategy, prices, base, 0.0, since, result, MIN_DAYS)

    def replay_prices(
        self,
        strategy: spec.InvestmentStrategy,
        prices: Prices,
        base: npt.NDArray[np.float64],
        cash: float,
        since: pendulum.Date,
        result: StrategyBacktest,
        min_days: int,
    ) -> tuple[StrategyBacktest, Curve | None]:
        days = len(prices.dates) - prices.first
        if days < min_days:
            result.reason = (
                f"Only {max(days, 0)} trading days with prices for every asset; "
                f"at least {min_days} are needed."
            )
            return result, None
        start_weights, start_cash = weights.target(
            strategy, prices.closes[: prices.first + 1], base, cash
        )
        result.weights = [
            spec.AssetWeight(symbol=symbol, weight=float(weight))
            for symbol, weight in zip(prices.symbols, start_weights, strict=True)
        ] + ([spec.AssetWeight(symbol=spec.CASH, weight=start_cash)] if start_cash else [])
        curve = self.simulate(strategy, prices, base, cash)
        if curve.dates[0] > since.add(days=10):
            result.excluded.append(
                f"History starts on {curve.dates[0]}, after the requested {since}: "
                "the first day every asset has a price."
            )
        return result, curve

    def simulate(
        self,
        strategy: spec.InvestmentStrategy,
        prices: Prices,
        base: npt.NDArray[np.float64],
        base_cash: float,
    ) -> Curve:
        closes = prices.closes
        first = prices.first
        target, cash = weights.target(strategy, closes[: first + 1], base, base_cash)
        units = target / closes[first]
        equity = np.ones(len(closes) - first)
        curve = Curve(dates=prices.dates[first:], equity=equity)
        for day in range(first + 1, len(closes)):
            holdings = units * closes[day]
            value = float(holdings.sum() + cash)
            new_month = prices.dates[day].month != prices.dates[day - 1].month
            if new_month and value > 0:
                target, target_cash = weights.target(strategy, closes[: day + 1], base, base_cash)
                if self.should_rebalance(strategy, prices.dates[day], holdings / value, target):
                    amount = float(np.abs(target * value - holdings).sum())
                    cost = amount * strategy.cost_rate
                    # One-way turnover: buys and sells (cash counted as an asset) are equal,
                    # so a full switch from one asset to another is 100%, not 200%. The cost
                    # is per leg: the broker charges on the sale and on the purchase.
                    moved = amount + abs(target_cash * value - cash)
                    curve.traded += moved / 2 / value
                    value -= cost
                    curve.costs += cost
                    units = target * value / closes[day]
                    cash = target_cash * value
                    curve.rebalances += 1
            equity[day - first] = value
        return curve

    def should_rebalance(
        self,
        strategy: spec.InvestmentStrategy,
        day: pendulum.Date,
        current: npt.NDArray[np.float64],
        target: npt.NDArray[np.float64],
    ) -> bool:
        match strategy.rebalance:
            case spec.Rebalance.never:
                return False
            case spec.Rebalance.calendar:
                return day.month in strategy.rebalance_months
            case spec.Rebalance.band:
                return bool((np.abs(current - target) > strategy.band).any())
