"""Named investment strategies: predefined ones from the research report and the user's
own, each described in plain words and replayed on past prices to compare them."""

from app.strategies.backtest import (
    Backtester,
    BacktestMetrics,
    CurvePoint,
    StrategyBacktest,
    Targets,
    cap_weights,
)
from app.strategies.catalog import BUILTIN, BUILTIN_KEYS
from app.strategies.spec import (
    CASH,
    AssetWeight,
    InvestmentStrategy,
    Rebalance,
    Universe,
    describe,
)
from app.strategies.store import StrategyStore
from app.strategies.targets import from_assets, from_holdings, resolve

__all__ = [
    "BUILTIN",
    "BUILTIN_KEYS",
    "CASH",
    "AssetWeight",
    "BacktestMetrics",
    "Backtester",
    "CurvePoint",
    "InvestmentStrategy",
    "Rebalance",
    "StrategyBacktest",
    "StrategyStore",
    "Targets",
    "Universe",
    "cap_weights",
    "describe",
    "from_assets",
    "from_holdings",
    "resolve",
]
