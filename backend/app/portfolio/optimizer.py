"""Walk-forward backtests of the strategies on the selected universe, with skfolio."""

import logging
import math
import warnings

import numpy as np
import polars as pl
import skfolio
from skfolio import model_selection

from app import warehouse
from app.portfolio import models, risk, strategies, tracker, universe

log = logging.getLogger(__name__)

INDEX_RETURNS = ("marts", "index_daily_returns")


class PortfolioOptimizer:
    def __init__(self, store: warehouse.Warehouse, experiments: tracker.ExperimentTracker) -> None:
        self.store = store
        self.experiments = experiments
        self.selector = universe.UniverseSelector(store)

    def returns(self, symbols: list[str], settlement: str) -> pl.DataFrame:
        """Daily returns on the dates every symbol has a bar: ``trade_date`` plus one column per
        symbol. No-trade days carry the close forward, so they count as a zero return."""
        placeholders = ", ".join(f":symbol_{index}" for index in range(len(symbols)))
        long = self.store.frame(
            f"""
            SELECT symbol, trade_date, close / LAG(close) OVER (
                PARTITION BY symbol ORDER BY trade_date
            ) - 1 AS daily_return
            FROM {warehouse.quote(*universe.CANDLES)}
            WHERE resolution = 'D' AND settlement = :settlement AND symbol IN ({placeholders})
            """,
            settlement=settlement,
            **{f"symbol_{index}": symbol for index, symbol in enumerate(symbols)},
        )
        wide = long.pivot(on="symbol", index="trade_date", values="daily_return")
        return wide.select("trade_date", *symbols).sort("trade_date").drop_nulls()

    def benchmark(self, symbol: str, dates: pl.Series) -> list[models.EquityPoint]:
        """The index growth over ``dates``; series breaks (null returns) count as flat days."""
        if INDEX_RETURNS[1] not in self.store.tables(INDEX_RETURNS[0]):
            return []
        index = self.store.frame(
            f"""
            SELECT trade_date, daily_return FROM {warehouse.quote(*INDEX_RETURNS)}
            WHERE symbol = :symbol
            """,
            symbol=symbol,
        )
        aligned = (
            pl.DataFrame({"trade_date": dates})
            .join(index, on="trade_date", how="left")
            .with_columns((1 + pl.col("daily_return").fill_null(0.0)).cum_prod().alias("value"))
        )
        return [
            models.EquityPoint(trade_date=row["trade_date"], value=row["value"])
            for row in aligned.iter_rows(named=True)
        ]

    def run(self, request: models.PortfolioRequest) -> models.PortfolioResult:
        tickers = self.selector.select(request.universe)
        symbols = [ticker.symbol for ticker in tickers if ticker.included]
        if len(symbols) < 2:
            raise universe.MissingDataError(
                f"Only {len(symbols)} ticker(s) pass the filters; loosen them to get at least 2."
            )
        returns = self.returns(symbols, request.universe.settlement)
        needed = request.train_bars + request.test_bars
        if returns.height < needed:
            raise universe.MissingDataError(
                f"The selected tickers share {returns.height} days of returns; the backtest needs "
                f"{needed} (train + test). Shorten the windows or load more history."
            )
        matrix = returns.select(symbols).to_numpy()
        dates = returns["trade_date"]
        # Without a cap, a strategy that needs one has nothing to optimize.
        chosen = [
            strategy
            for strategy in request.strategies
            if request.risk_cap is not None or strategy not in strategies.NEED_CAP
        ]
        results = [self.backtest(strategy, request, matrix, symbols, dates) for strategy in chosen]
        out_of_sample = dates[request.train_bars :]
        result = models.PortfolioResult(
            start=out_of_sample[0],
            end=out_of_sample[-1],
            observations=returns.height,
            universe=tickers,
            strategies=results,
            benchmark=self.benchmark(request.benchmark, out_of_sample),
        )
        result.experiment = self.experiments.record(request, result)
        return result

    def backtest(
        self,
        strategy: models.Strategy,
        request: models.PortfolioRequest,
        matrix: np.ndarray,
        symbols: list[str],
        dates: pl.Series,
    ) -> models.StrategyResult:
        label = strategies.STRATEGIES[strategy][0]
        walk_forward = model_selection.WalkForward(
            train_size=request.train_bars, test_size=request.test_bars
        )
        try:
            with warnings.catch_warnings():
                # Solvers warn about inaccurate solutions on near-singular covariances.
                warnings.simplefilter("ignore")
                prediction = model_selection.cross_val_predict(
                    strategies.estimator(strategy, request.max_weight, request.risk_cap),
                    matrix,
                    cv=walk_forward,
                    portfolio_params={"compounded": True},
                )
                if not isinstance(prediction, skfolio.MultiPeriodPortfolio):
                    raise TypeError("a walk-forward backtest yields one multi-period portfolio")
                current = strategies.estimator(strategy, request.max_weight, request.risk_cap)
                current.fit(matrix[-request.train_bars :])
                partial_rows, partial_returns = self.partial_window(strategy, request, matrix)
        # Solver and estimator failures come as many exception types; report them per strategy.
        except Exception as error:
            log.warning("Portfolio strategy %s failed: %s", strategy, error)
            return models.StrategyResult(
                strategy=strategy,
                label=label,
                weights=[],
                metrics=None,
                equity=[],
                error=str(error),
            )
        period_returns = np.asarray(prediction.returns, dtype=np.float64)
        folds = list(walk_forward.split(matrix))
        # On a numpy matrix, skfolio numbers each fold's observations from 0; the folds' test
        # indices are the rows of `dates`.
        observations = np.concatenate([test for _, test in folds])
        equity = np.cumprod(1 + period_returns)
        start = equity[-1] if len(equity) else 1.0
        partial_equity = start * np.cumprod(1 + partial_returns)
        weights = np.asarray(current.weights_, dtype=np.float64)
        return models.StrategyResult(
            strategy=strategy,
            label=label,
            weights=sorted(
                (
                    models.Weight(symbol=symbol, weight=float(weight))
                    for symbol, weight in zip(symbols, weights, strict=True)
                    if weight > 1e-4
                ),
                key=lambda item: -item.weight,
            ),
            metrics=models.Metrics(
                annualized_return=finite(prediction.annualized_mean),
                annualized_volatility=finite(prediction.annualized_standard_deviation),
                sharpe=finite(prediction.annualized_sharpe_ratio),
                sortino=finite(prediction.annualized_sortino_ratio),
                max_drawdown=finite(prediction.max_drawdown),
                cvar_95=finite(prediction.cvar),
                cdar_95=finite(prediction.cdar),
                calmar=finite(prediction.calmar_ratio),
                total_return=finite(equity[-1] - 1) if len(equity) else None,
            ),
            equity=[
                models.EquityPoint(trade_date=dates[int(index)], value=float(value))
                for index, value in zip(observations, equity, strict=True)
            ],
            partial_equity=[
                models.EquityPoint(trade_date=dates[int(index)], value=float(value))
                for index, value in zip(partial_rows, partial_equity, strict=True)
            ],
            risk=risk_check(strategy, request.risk_cap, matrix, folds, prediction, period_returns),
        )

    def partial_window(
        self, strategy: models.Strategy, request: models.PortfolioRequest, matrix: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """The rows after the last whole test window, and their daily returns at the weights
        fit on the train window before them. Both empty when the windows fit exactly."""
        folds = model_selection.WalkForward(
            train_size=request.train_bars, test_size=request.test_bars, reduce_test=True
        ).split(matrix)
        *_, (train, test) = folds
        if len(test) == request.test_bars:
            return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
        estimator = strategies.estimator(strategy, request.max_weight, request.risk_cap)
        estimator.fit(matrix[train])
        return test, matrix[test] @ np.asarray(estimator.weights_, dtype=np.float64)


def risk_check(
    strategy: models.Strategy,
    cap: models.RiskCap | None,
    matrix: np.ndarray,
    folds: list[tuple[np.ndarray, np.ndarray]],
    prediction: skfolio.MultiPeriodPortfolio,
    period_returns: np.ndarray,
) -> models.RiskCheck | None:
    """Each rebalance's weights scored on the training window they were fit on, and the
    out-of-sample returns scored on the cap's measure."""
    if cap is None:
        return None
    # Solvers meet a constraint within their tolerance; don't count that as over the cap.
    tolerance = 1.001
    over = sum(
        risk.score(matrix[train] @ np.asarray(portfolio.weights, dtype=np.float64), cap.measure)
        > cap.limit * tolerance
        for (train, _), portfolio in zip(folds, prediction.portfolios, strict=True)
    )
    realized = finite(risk.score(period_returns, cap.measure)) if len(period_returns) > 1 else None
    return models.RiskCheck(
        measure=cap.measure,
        limit=cap.limit,
        enforced=strategy in strategies.ENFORCE_CAP,
        realized=realized,
        breached=realized is not None and realized > cap.limit,
        windows=len(folds),
        windows_over_cap=over,
    )


def finite(value: object) -> float | None:
    number = float(value) if isinstance(value, int | float | np.floating) else math.nan
    return number if math.isfinite(number) else None
