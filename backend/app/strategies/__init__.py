"""Named investment strategies: predefined ones from the research reports and the user's
own, each described in plain words and replayed on past prices to compare them, with
risk-first metrics, luck-adjusted Sharpe ratios, bootstrap ranges, robustness sweeps and
a live incubation track."""

from app.strategies.backtest import (
    MIN_DAYS,
    Backtester,
    CurvePoint,
    Prices,
    StrategyBacktest,
    Targets,
)
from app.strategies.catalog import BUILTIN, BUILTIN_KEYS
from app.strategies.incubation import Incubation, Incubator
from app.strategies.replay import Replayer
from app.strategies.spec import (
    CASH,
    AssetWeight,
    ComponentWeight,
    InvestmentStrategy,
    Rebalance,
    Universe,
    Weighting,
    describe,
    fingerprint,
)
from app.strategies.stats import (
    BacktestMetrics,
    Band,
    Confidence,
    DrawdownOdds,
    PeriodReturn,
    Relative,
    Uncertainty,
)
from app.strategies.store import IncubationStore, StrategyStore, TrialStore
from app.strategies.sweep import (
    GridCell,
    GridRequest,
    GridResult,
    StartPoint,
    StartRequest,
    StartResult,
    SweepPoint,
    SweepRequest,
    SweepResult,
    grid_2d_variants,
    grid_variants,
    parameters,
    replay_grid,
    replay_grid_2d,
    replay_start_years,
)
from app.strategies.targets import from_assets, from_holdings, resolve
from app.strategies.weights import cap_weights

__all__ = [
    "BUILTIN",
    "BUILTIN_KEYS",
    "CASH",
    "MIN_DAYS",
    "AssetWeight",
    "BacktestMetrics",
    "Backtester",
    "Prices",
    "Band",
    "ComponentWeight",
    "Confidence",
    "CurvePoint",
    "DrawdownOdds",
    "Incubation",
    "IncubationStore",
    "Incubator",
    "InvestmentStrategy",
    "PeriodReturn",
    "Rebalance",
    "Relative",
    "Replayer",
    "StrategyBacktest",
    "StrategyStore",
    "GridCell",
    "GridRequest",
    "GridResult",
    "StartPoint",
    "StartRequest",
    "StartResult",
    "SweepPoint",
    "SweepRequest",
    "SweepResult",
    "Targets",
    "TrialStore",
    "Uncertainty",
    "Universe",
    "Weighting",
    "cap_weights",
    "describe",
    "fingerprint",
    "from_assets",
    "from_holdings",
    "grid_2d_variants",
    "grid_variants",
    "parameters",
    "replay_grid",
    "replay_grid_2d",
    "replay_start_years",
    "resolve",
]
