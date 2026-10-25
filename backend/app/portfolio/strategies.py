"""The optimization strategies, as skfolio estimators."""

from collections.abc import Callable

import skfolio
from skfolio import optimization

from app.portfolio import models

Estimator = optimization.BaseOptimization

STRATEGIES: dict[models.Strategy, tuple[str, str]] = {
    models.Strategy.equal_weight: (
        "Equal weight",
        "Every ticker gets the same weight (1/N). Hard to beat out of sample; the baseline.",
    ),
    models.Strategy.inverse_volatility: (
        "Inverse volatility",
        "Weights proportional to 1 / volatility: calmer tickers get more. Ignores correlations.",
    ),
    models.Strategy.min_variance: (
        "Minimum variance",
        "The mix with the lowest volatility given the tickers' correlations (Markowitz).",
    ),
    models.Strategy.max_sharpe: (
        "Maximum Sharpe",
        "The mix with the best return per unit of volatility on the training window "
        "(the tangency portfolio). Sensitive to noisy return estimates; falls back to minimum "
        "variance on windows where no mix has a positive expected return.",
    ),
    models.Strategy.min_cvar: (
        "Minimum CVaR",
        "The mix with the smallest average loss on its worst 5 % of days.",
    ),
    models.Strategy.risk_parity: (
        "Risk parity",
        "Each ticker contributes the same share of the portfolio's volatility.",
    ),
    models.Strategy.max_diversification: (
        "Maximum diversification",
        "Maximizes the ratio of the weighted volatilities to the portfolio volatility: "
        "the most diversification from correlations.",
    ),
    models.Strategy.hrp: (
        "Hierarchical risk parity",
        "López de Prado: clusters correlated tickers, then splits risk between clusters. "
        "Robust without inverting the covariance matrix.",
    ),
    models.Strategy.herc: (
        "Hierarchical equal risk contribution",
        "Like HRP, but each cluster contributes equal risk: more balanced across clusters.",
    ),
}


def estimator(strategy: models.Strategy, max_weight: float) -> Estimator:
    """A fresh, unfitted estimator. Long-only and fully invested; ``max_weight`` caps a ticker
    where the method supports it."""
    factories: dict[models.Strategy, Callable[[], Estimator]] = {
        models.Strategy.equal_weight: optimization.EqualWeighted,
        models.Strategy.inverse_volatility: optimization.InverseVolatility,
        models.Strategy.min_variance: lambda: optimization.MeanRisk(
            objective_function=optimization.ObjectiveFunction.MINIMIZE_RISK,
            risk_measure=skfolio.RiskMeasure.VARIANCE,
            max_weights=max_weight,
        ),
        # When no mix has a positive expected return on the window the ratio has no
        # maximum; fall back to minimum variance for that window.
        models.Strategy.max_sharpe: lambda: optimization.MeanRisk(
            objective_function=optimization.ObjectiveFunction.MAXIMIZE_RATIO,
            risk_measure=skfolio.RiskMeasure.VARIANCE,
            max_weights=max_weight,
            fallback=optimization.MeanRisk(
                objective_function=optimization.ObjectiveFunction.MINIMIZE_RISK,
                risk_measure=skfolio.RiskMeasure.VARIANCE,
                max_weights=max_weight,
            ),
        ),
        models.Strategy.min_cvar: lambda: optimization.MeanRisk(
            objective_function=optimization.ObjectiveFunction.MINIMIZE_RISK,
            risk_measure=skfolio.RiskMeasure.CVAR,
            max_weights=max_weight,
        ),
        models.Strategy.risk_parity: lambda: optimization.RiskBudgeting(
            risk_measure=skfolio.RiskMeasure.VARIANCE, max_weights=max_weight
        ),
        models.Strategy.max_diversification: lambda: optimization.MaximumDiversification(
            max_weights=max_weight
        ),
        models.Strategy.hrp: lambda: optimization.HierarchicalRiskParity(max_weights=max_weight),
        models.Strategy.herc: lambda: optimization.HierarchicalEqualRiskContribution(
            max_weights=max_weight
        ),
    }
    return factories[strategy]()


def infos() -> list[models.StrategyInfo]:
    return [
        models.StrategyInfo(strategy=strategy, label=label, description=description)
        for strategy, (label, description) in STRATEGIES.items()
    ]
