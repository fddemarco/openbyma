"""Requests and results of the portfolio optimizer."""

import datetime
import enum

import pydantic

from app import models as app_models


class Strategy(enum.StrEnum):
    equal_weight = "equal_weight"
    inverse_volatility = "inverse_volatility"
    min_variance = "min_variance"
    max_sharpe = "max_sharpe"
    min_cvar = "min_cvar"
    risk_parity = "risk_parity"
    max_diversification = "max_diversification"
    hrp = "hrp"
    herc = "herc"


class StrategyInfo(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    strategy: Strategy
    label: str
    description: str


class UniverseFilter(pydantic.BaseModel):
    """Which tickers the optimizer may hold. Liquidity is measured over ``lookback_bars``."""

    settlement: str = "24HS"
    panels: list[str] = ["leading-equity", "general-equity"]
    # Returns in different currencies don't mix; ARS by default (USD tickers end in D).
    currencies: list[str] = ["ARS"]
    lookback_bars: int = pydantic.Field(120, ge=20, le=730)
    # Average daily traded value (close × volume, zero on days without trades).
    min_avg_turnover: float = pydantic.Field(50_000_000, ge=0)
    # Share of the lookback's market days the ticker traded on.
    min_traded_share: float = pydantic.Field(0.95, ge=0, le=1)
    max_assets: int = pydantic.Field(25, ge=2, le=100)


class UniverseTicker(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    symbol: str
    settlement: str
    currency: str | None
    panel: str | None
    bars: int
    avg_turnover: float
    traded_share: float
    included: bool
    reason: str | None = None  # why an excluded ticker was left out


class PortfolioRequest(pydantic.BaseModel):
    universe: UniverseFilter = UniverseFilter()
    strategies: list[Strategy] = list(Strategy)
    # Walk-forward backtest: fit on `train_bars`, hold for `test_bars`, roll forward.
    train_bars: int = pydantic.Field(120, ge=20, le=500)
    test_bars: int = pydantic.Field(20, ge=1, le=250)
    max_weight: float = pydantic.Field(0.25, gt=0, le=1)
    benchmark: str = "M"


class Metrics(pydantic.BaseModel):
    """Out-of-sample backtest figures, annualized over 252 days; drawdown and CVaR are losses."""

    model_config = app_models.READ_CONFIG

    annualized_return: float | None
    annualized_volatility: float | None
    sharpe: float | None
    sortino: float | None
    max_drawdown: float | None
    cvar_95: float | None
    calmar: float | None
    total_return: float | None


class Weight(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    symbol: str
    weight: float


class EquityPoint(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    trade_date: datetime.date
    value: float  # growth of 1 invested at the start of the out-of-sample period


class StrategyResult(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    strategy: Strategy
    label: str
    weights: list[Weight]  # fit on the latest `train_bars`: the allocation to hold now
    metrics: Metrics | None
    equity: list[EquityPoint]
    # The last days, too few for a whole rebalance window: held at the weights the next refit
    # would pick, continuing `equity`, and left out of the metrics.
    partial_equity: list[EquityPoint] = []
    error: str | None = None


class ExperimentRef(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    project: str
    group: str  # one group per optimizer run; one trackio run per strategy
    dashboard_url: str


class PortfolioResult(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    start: datetime.date  # first out-of-sample day
    end: datetime.date
    observations: int  # common daily returns used
    universe: list[UniverseTicker]
    strategies: list[StrategyResult]
    benchmark: list[EquityPoint]
    experiment: ExperimentRef | None = None


class ExperimentInfo(pydantic.BaseModel):
    model_config = app_models.READ_CONFIG

    project: str
    dashboard_url: str
    directory: str
    command: str
