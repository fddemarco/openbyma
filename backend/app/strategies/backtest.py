"""Replay a strategy on past Yahoo prices: what would have happened since a start date.

Daily closes adjusted for dividends and splits, in dollars; cash earns nothing. Trades
happen at the close of the first trading day of a month, when a rule calls for them.
A strategy that can't be replayed (no holdings, no prices, too little history) gets a
result with status ``no_result`` and the reason, never an error.
"""

import dataclasses
import datetime
import logging
import math
from collections.abc import Sequence
from typing import Literal

import numpy as np
import numpy.typing as npt
import pendulum
import polars as pl
import pydantic

from app import models, warehouse
from app.strategies import spec

log = logging.getLogger(__name__)

TRADING_DAYS = 252
MIN_DAYS = 60
MAX_POINTS = 400
MIN_VOLATILITY = 1e-6
YAHOO = ("yahoo", "candles")


class CurvePoint(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    trade_date: datetime.date
    value: float = pydantic.Field(description="Growth of 1 dollar invested at the start")


class BacktestMetrics(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    total_return: float
    annual_return: float
    volatility: float = pydantic.Field(description="Annualized, of daily returns")
    max_drawdown: float = pydantic.Field(description="Largest fall from a previous high (<= 0)")
    sharpe: float | None = pydantic.Field(description="Annual return / volatility, cash at 0%")
    rebalances: int
    turnover: float = pydantic.Field(description="Traded amount per year / portfolio value")
    costs: float = pydantic.Field(description="Trading costs paid, as a fraction of the start")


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
    metrics: BacktestMetrics | None = None
    equity: list[CurvePoint] = pydantic.Field(default_factory=list)


@dataclasses.dataclass
class Targets:
    """Starting weights: asset symbol -> weight, CASH included."""

    weights: dict[str, float]
    excluded: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Prices:
    dates: list[pendulum.Date]
    symbols: list[str]
    closes: npt.NDArray[np.float64]  # days x symbols
    averages: npt.NDArray[np.float64] | None  # trend averages, NaN until the window fills


def cap_weights(
    weights: npt.NDArray[np.float64], cash: float, cap: float
) -> tuple[npt.NDArray[np.float64], float]:
    """Clip every weight to ``cap`` and spread the excess over the uncapped ones, in
    proportion; what nobody can take goes to cash."""
    weights = weights.copy()
    for _ in range(len(weights) + 1):
        over = weights > cap + 1e-12
        if not over.any():
            break
        excess = float((weights[over] - cap).sum())
        weights[over] = cap
        room = weights < cap - 1e-12
        if not room.any():
            cash += excess
            break
        base = weights[room]
        share = base / base.sum() if base.sum() > 0 else np.full(len(base), 1 / len(base))
        weights[room] = base + excess * share
    return weights, cash


def metrics_of(
    equity: npt.NDArray[np.float64], rebalances: int, traded: float, costs: float
) -> BacktestMetrics:
    daily = equity[1:] / equity[:-1] - 1
    years = max(len(daily) / TRADING_DAYS, 1 / TRADING_DAYS)
    total = float(equity[-1] / equity[0] - 1)
    annual = (1 + total) ** (1 / years) - 1 if total > -1 else -1.0
    volatility = float(daily.std(ddof=1) * math.sqrt(TRADING_DAYS)) if len(daily) > 1 else 0.0
    peaks = np.maximum.accumulate(equity)
    return BacktestMetrics(
        total_return=total,
        annual_return=annual,
        volatility=volatility,
        max_drawdown=float((equity / peaks - 1).min()),
        sharpe=annual / volatility if volatility > MIN_VOLATILITY else None,
        rebalances=rebalances,
        turnover=traded / years,
        costs=costs,
    )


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
        self, symbols: Sequence[str], since: pendulum.Date, trend_window: int | None
    ) -> Prices | None:
        if not symbols or YAHOO[1] not in self.store.tables(YAHOO[0]):
            return None
        lead = math.ceil((trend_window or 0) * 1.6) + 10
        placeholders = ", ".join(f":symbol_{i}" for i in range(len(symbols)))
        frame = self.store.frame(
            f"SELECT symbol, trade_date, {self.price_column()} AS price "
            f"FROM {warehouse.quote(*YAHOO)} "
            f"WHERE close > 0 AND trade_date >= :since AND symbol IN ({placeholders})",
            since=since.subtract(days=lead),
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
        wide = wide.select(["trade_date", *found])
        closes = wide.select(found).to_numpy().astype(np.float64)
        averages = None
        if trend_window:
            averages = (
                wide.select(pl.col(found).rolling_mean(window_size=trend_window))
                .to_numpy()
                .astype(np.float64)
            )
        dates = [pendulum.Date(d.year, d.month, d.day) for d in wide["trade_date"].to_list()]
        complete = ~np.isnan(closes).any(axis=1)
        keep = np.array([day >= since for day in dates]) & complete
        if not keep.any():
            return Prices(dates=[], symbols=found, closes=np.zeros((0, len(found))), averages=None)
        return Prices(
            dates=[day for day, kept in zip(dates, keep, strict=True) if kept],
            symbols=found,
            closes=closes[keep],
            averages=averages[keep] if averages is not None else None,
        )

    def run(
        self, strategy: spec.InvestmentStrategy, targets: Targets, years: int
    ) -> StrategyBacktest:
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
            return result
        assets = [symbol for symbol in targets.weights if symbol != spec.CASH]
        since = self.today.subtract(years=years)
        prices = self.prices(assets, since, strategy.trend_window)
        priced = set(prices.symbols) if prices else set()
        missing = [symbol for symbol in assets if symbol not in priced]
        result.excluded += [f"{symbol}: no Yahoo prices loaded" for symbol in missing]
        if prices is None or (assets and not priced):
            result.reason = "None of the assets has Yahoo prices loaded."
            return result
        if len(prices.dates) < MIN_DAYS:
            result.reason = (
                f"Only {len(prices.dates)} trading days with prices for every asset; "
                f"at least {MIN_DAYS} are needed."
            )
            return result
        kept_total = sum(
            weight for symbol, weight in targets.weights.items() if symbol not in missing
        )
        base = np.array([targets.weights[symbol] / kept_total for symbol in prices.symbols])
        cash = targets.weights.get(spec.CASH, 0) / kept_total
        start_weights, start_cash = self.target_at(strategy, prices, 0, base, cash)
        result.weights = [
            spec.AssetWeight(symbol=symbol, weight=float(weight))
            for symbol, weight in zip(prices.symbols, start_weights, strict=True)
        ] + ([spec.AssetWeight(symbol=spec.CASH, weight=start_cash)] if start_cash else [])
        equity, rebalances, traded, costs = self.simulate(strategy, prices, base, cash)
        result.status = "ok"
        result.start = prices.dates[0]
        result.end = prices.dates[-1]
        result.metrics = metrics_of(equity, rebalances, traded, costs)
        step = max(1, math.ceil(len(equity) / MAX_POINTS))
        indexes = [*range(0, len(equity) - 1, step), len(equity) - 1]
        result.equity = [
            CurvePoint(trade_date=prices.dates[i], value=float(equity[i])) for i in indexes
        ]
        if prices.dates[0] > since.add(days=10):
            result.excluded.append(
                f"History starts on {prices.dates[0]}, after the requested {since}: "
                "the first day every asset has a price."
            )
        return result

    def target_at(
        self,
        strategy: spec.InvestmentStrategy,
        prices: Prices,
        day: int,
        base: npt.NDArray[np.float64],
        cash: float,
    ) -> tuple[npt.NDArray[np.float64], float]:
        weights = base.copy()
        if strategy.equal_weight and len(weights):
            weights = np.full(len(weights), (1 - cash) / len(weights))
        if strategy.position_cap:
            weights, cash = cap_weights(weights, cash, strategy.position_cap)
        if prices.averages is not None:
            average = prices.averages[day]
            below = ~np.isnan(average) & (prices.closes[day] < average)
            cash += float(weights[below].sum())
            weights[below] = 0
        return weights, cash

    def simulate(
        self,
        strategy: spec.InvestmentStrategy,
        prices: Prices,
        base: npt.NDArray[np.float64],
        base_cash: float,
    ) -> tuple[npt.NDArray[np.float64], int, float, float]:
        """Equity curve (1 at the start), rebalances, amount traded / value, costs paid."""
        closes = prices.closes
        weights, cash = self.target_at(strategy, prices, 0, base, base_cash)
        units = weights / closes[0]
        equity = np.ones(len(closes))
        rebalances, traded, costs = 0, 0.0, 0.0
        for day in range(1, len(closes)):
            holdings = units * closes[day]
            value = float(holdings.sum() + cash)
            new_month = prices.dates[day].month != prices.dates[day - 1].month
            if new_month and value > 0:
                target, target_cash = self.target_at(strategy, prices, day, base, base_cash)
                if self.should_rebalance(strategy, prices.dates[day], holdings / value, target):
                    amount = float(np.abs(target * value - holdings).sum())
                    cost = amount * strategy.cost_rate
                    value -= cost
                    costs += cost
                    traded += amount / (value + cost)
                    units = target * value / closes[day]
                    cash = target_cash * value
                    rebalances += 1
            equity[day] = value
        return equity, rebalances, traded, costs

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
