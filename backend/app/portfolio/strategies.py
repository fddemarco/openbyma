"""The optimization strategies, as skfolio estimators."""

from collections.abc import Callable
from typing import Literal

import skfolio
from skfolio import moments, optimization, prior

from app.portfolio import models, risk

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
    models.Strategy.max_return_capped: (
        "Max return under the risk cap",
        "The mix with the highest expected return whose risk stays under the cap: the "
        "classic risk-budgeted portfolio. Expected returns are shrunk toward their common "
        "mean (James-Stein, Jorion 1986), but return estimates stay noisy (DeMiguel et al. "
        "2009), so the cap does most of the work. "
        "Needs a risk cap.",
    ),
}

# MeanRisk strategies take the cap as a hard constraint; the others size by heuristics.
ENFORCE_CAP = frozenset(
    {
        models.Strategy.min_variance,
        models.Strategy.max_sharpe,
        models.Strategy.min_cvar,
        models.Strategy.max_return_capped,
    }
)
NEED_CAP = frozenset({models.Strategy.max_return_capped})

RISK_MEASURES = {
    models.RiskMeasure.volatility: skfolio.RiskMeasure.STANDARD_DEVIATION,
    models.RiskMeasure.cvar: skfolio.RiskMeasure.CVAR,
    models.RiskMeasure.cdar: skfolio.RiskMeasure.CDAR,
}


def estimator(
    strategy: models.Strategy, max_weight: float, cap: models.RiskCap | None = None
) -> Estimator:
    """A fresh, unfitted estimator. Long-only and fully invested; ``max_weight`` caps a ticker
    where the method supports it. With ``cap``, MeanRisk strategies take it as a constraint."""
    if cap is not None and strategy in ENFORCE_CAP:
        return capped(strategy, max_weight, cap)
    if strategy in NEED_CAP:
        raise ValueError("this strategy needs a risk cap")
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


def capped(strategy: models.Strategy, max_weight: float, cap: models.RiskCap) -> Estimator:
    """A MeanRisk strategy under ``cap``. When no mix meets the cap on a window, it falls back to
    the least risky mix on the cap's measure: the closest the window can get.

    Risk stays on the sample covariance, the one the cap is checked and reported on: a
    Ledoit-Wolf covariance under the constraint let concentrated mixes through that ran above
    the cap on the sample. The long-only and weight caps already shrink (Jagannathan & Ma)."""
    measure = RISK_MEASURES[cap.measure]
    bounds = risk.limits(cap)
    empirical = prior.EmpiricalPrior()
    least_risky = mean_risk(
        optimization.ObjectiveFunction.MINIMIZE_RISK, measure, empirical, max_weight, risk.Limits()
    )
    if strategy == models.Strategy.min_variance:
        return mean_risk(
            optimization.ObjectiveFunction.MINIMIZE_RISK,
            skfolio.RiskMeasure.VARIANCE,
            empirical,
            max_weight,
            bounds,
            [least_risky],
        )
    if strategy == models.Strategy.max_sharpe:
        # No maximum ratio when no capped mix has a positive expected return: then the capped
        # minimum variance, then the least risky mix.
        capped_min_variance = mean_risk(
            optimization.ObjectiveFunction.MINIMIZE_RISK,
            skfolio.RiskMeasure.VARIANCE,
            empirical,
            max_weight,
            bounds,
        )
        return mean_risk(
            optimization.ObjectiveFunction.MAXIMIZE_RATIO,
            skfolio.RiskMeasure.VARIANCE,
            empirical,
            max_weight,
            bounds,
            [capped_min_variance, least_risky],
        )
    if strategy == models.Strategy.min_cvar:
        return mean_risk(
            optimization.ObjectiveFunction.MINIMIZE_RISK,
            skfolio.RiskMeasure.CVAR,
            empirical,
            max_weight,
            bounds,
            [least_risky],
        )
    shrunk_returns = prior.EmpiricalPrior(mu_estimator=moments.ShrunkMu())
    return mean_risk(
        optimization.ObjectiveFunction.MAXIMIZE_RETURN,
        measure,
        shrunk_returns,
        max_weight,
        bounds,
        [least_risky],
    )


def mean_risk(
    objective: optimization.ObjectiveFunction,
    measure: skfolio.RiskMeasure,
    prior_estimator: prior.EmpiricalPrior,
    max_weight: float,
    bounds: risk.Limits,
    fallback: list[Estimator | Literal["previous_weights"]] | None = None,
) -> Estimator:
    return optimization.MeanRisk(
        objective_function=objective,
        risk_measure=measure,
        prior_estimator=prior_estimator,
        max_weights=max_weight,
        max_standard_deviation=bounds.max_standard_deviation,
        max_cvar=bounds.max_cvar,
        max_cdar=bounds.max_cdar,
        fallback=fallback,
    )


def infos() -> list[models.StrategyInfo]:
    return [
        models.StrategyInfo(
            strategy=strategy,
            label=label,
            description=description,
            enforces_cap=strategy in ENFORCE_CAP,
            needs_cap=strategy in NEED_CAP,
        )
        for strategy, (label, description) in STRATEGIES.items()
    ]
