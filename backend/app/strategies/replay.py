"""Replays with everything around them: blends of other strategies, the benchmark
comparison, the luck-adjusted Sharpe ratio and bootstrap ranges."""

from collections.abc import Callable, Sequence

import pendulum

from app.strategies import backtest, spec, stats

TargetsOf = Callable[[spec.InvestmentStrategy], backtest.Targets]


class Replayer:
    def __init__(
        self,
        backtester: backtest.Backtester,
        catalog: Sequence[spec.InvestmentStrategy],
        targets_of: TargetsOf,
        benchmark: str | None = None,
        trials: int = 1,
    ) -> None:
        self.backtester = backtester
        self.catalog = {strategy.key: strategy for strategy in catalog}
        self.targets_of = targets_of
        self.benchmark = benchmark
        self.trials = trials
        self.benchmarks: dict[pendulum.Date, backtest.Curve | None] = {}

    def since(self, years: int) -> pendulum.Date:
        return self.backtester.today.subtract(years=years)

    def run(
        self, strategy: spec.InvestmentStrategy, years: int, detail: bool = False
    ) -> backtest.StrategyBacktest:
        return self.run_since(strategy, self.since(years), detail)

    def run_since(
        self,
        strategy: spec.InvestmentStrategy,
        since: pendulum.Date,
        detail: bool = False,
        min_days: int = backtest.MIN_DAYS,
    ) -> backtest.StrategyBacktest:
        result, curve = self.curve(strategy, since, min_days)
        if curve is None:
            return result
        backtest.fill(result, curve, detail)
        reference = self.benchmark_curve(since)
        if reference is not None and self.benchmark:
            result.relative = stats.relative_to(
                curve.equity, curve.dates, reference.equity, reference.dates, self.benchmark
            )
        result.confidence = stats.confidence_of(curve.daily(), self.trials)
        if detail:
            result.uncertainty = stats.uncertainty_of(curve.daily())
        return result

    def curve(
        self,
        strategy: spec.InvestmentStrategy,
        since: pendulum.Date,
        min_days: int = backtest.MIN_DAYS,
        targets: backtest.Targets | None = None,
    ) -> tuple[backtest.StrategyBacktest, backtest.Curve | None]:
        """``targets`` replaces the strategy's own starting weights (not for blends)."""
        if strategy.universe is not spec.Universe.blend:
            chosen = targets if targets is not None else self.targets_of(strategy)
            return self.backtester.replay(strategy, chosen, since, min_days)
        return self.blend(strategy, since)

    def blend(
        self, strategy: spec.InvestmentStrategy, since: pendulum.Date
    ) -> tuple[backtest.StrategyBacktest, backtest.Curve | None]:
        result = backtest.StrategyBacktest(key=strategy.key, name=strategy.name, status="no_result")
        curves: dict[str, backtest.Curve] = {}
        shares: dict[str, float] = {}
        for component in strategy.components:
            found = self.catalog.get(component.key)
            if found is None:
                result.excluded.append(f"{component.key}: no such strategy")
                continue
            if found.universe is spec.Universe.blend:
                result.excluded.append(f"{component.key}: a blend can't hold another blend")
                continue
            if component.weight <= 0:
                continue
            part, part_curve = self.backtester.replay(found, self.targets_of(found), since)
            if part_curve is None:
                result.excluded.append(f"{component.key}: {part.reason}")
                continue
            curves[component.key] = part_curve
            shares[component.key] = component.weight
        if not curves:
            result.reason = "None of the blended strategies could be replayed."
            return result, None
        return self.backtester.replay_curves(strategy, curves, shares, since, result)

    def benchmark_strategy(self) -> spec.InvestmentStrategy | None:
        if not self.benchmark:
            return None
        return spec.InvestmentStrategy(
            key="benchmark",
            name=f"{self.benchmark} (benchmark)",
            universe=spec.Universe.custom,
            assets=[spec.AssetWeight(symbol=self.benchmark, weight=1)],
        )

    def benchmark_curve(self, since: pendulum.Date) -> backtest.Curve | None:
        if since not in self.benchmarks:
            strategy = self.benchmark_strategy()
            self.benchmarks[since] = (
                self.backtester.replay(strategy, self.targets_of(strategy), since, 2)[1]
                if strategy
                else None
            )
        return self.benchmarks[since]

    def benchmark_result(self, years: int) -> backtest.StrategyBacktest | None:
        strategy = self.benchmark_strategy()
        if strategy is None:
            return None
        result, curve = self.backtester.replay(
            strategy, self.targets_of(strategy), self.since(years)
        )
        return backtest.fill(result, curve, False) if curve else result
