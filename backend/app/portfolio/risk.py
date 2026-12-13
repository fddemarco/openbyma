"""Risk caps: the measures a cap can limit, their presets and references, and how a portfolio's
returns score on each.

Presets come from two years (2024-12 to 2026-12) of daily ARS returns of 20 leading-panel
stocks over 120-bar windows: the median minimum-volatility mix (25 % weight cap) ran at about
30 % a year, equal weight at 44 % and a single stock at 52 %; CVaR 95 at 3.4 %, 4.6 % and 6.4 %
a day; CDaR 95 at 9 % (minimum-CDaR mix), 22 % and 51 %. Conservative sits a little above
what the least risky mix reaches, so it binds on most windows and is out of reach on the
roughest; moderate sits near equal weight; aggressive near a single stock.
"""

import dataclasses
import math

import numpy as np
import numpy.typing as npt
from skfolio import measures

from app.portfolio import models

TRADING_DAYS = 252
CONFIDENCE = 0.95

MARKOWITZ = models.Reference(
    title="Markowitz (1952), Portfolio Selection, Journal of Finance",
    url="https://doi.org/10.1111/j.1540-6261.1952.tb01525.x",
)
JAGANNATHAN_MA = models.Reference(
    title="Jagannathan & Ma (2003), Risk Reduction in Large Portfolios: Why Imposing the "
    "Wrong Constraints Helps, Journal of Finance",
    url="https://doi.org/10.1111/1540-6261.00580",
)
ROCKAFELLAR_URYASEV = models.Reference(
    title="Rockafellar & Uryasev (2000), Optimization of Conditional Value-at-Risk, "
    "Journal of Risk",
    url="https://doi.org/10.21314/JOR.2000.038",
)
ARTZNER = models.Reference(
    title="Artzner, Delbaen, Eber & Heath (1999), Coherent Measures of Risk, Mathematical Finance",
    url="https://doi.org/10.1111/1467-9965.00068",
)
CHEKHLOV = models.Reference(
    title="Chekhlov, Uryasev & Zabarankin (2005), Drawdown Measure in Portfolio "
    "Optimization, International Journal of Theoretical and Applied Finance",
    url="https://doi.org/10.1142/S0219024905002767",
)
SKFOLIO = models.Reference(
    title="skfolio MeanRisk: the solver behind every cap",
    url="https://skfolio.org/generated/skfolio.optimization.MeanRisk.html",
)

PROFILE_LABELS = {
    models.RiskProfile.conservative: "Conservative",
    models.RiskProfile.moderate: "Moderate",
    models.RiskProfile.aggressive: "Aggressive",
}


def presets(conservative: float, moderate: float, aggressive: float) -> list[models.RiskPreset]:
    limits = zip(PROFILE_LABELS.items(), (conservative, moderate, aggressive), strict=True)
    return [
        models.RiskPreset(profile=profile, label=label, limit=limit)
        for (profile, label), limit in limits
    ]


MEASURES: dict[models.RiskMeasure, models.RiskMeasureInfo] = {
    models.RiskMeasure.volatility: models.RiskMeasureInfo(
        measure=models.RiskMeasure.volatility,
        label="Volatility / yr",
        method="Mean-variance with a volatility ceiling (Markowitz), a second-order cone "
        "constraint on the sample covariance of the training window.",
        definition="Standard deviation of daily portfolio returns, annualized (x sqrt 252).",
        interpretation="How bumpy the ride is, up and down alike. The best-understood measure "
        "and the most stable to estimate; it treats gains as risk and underrates fat-tailed "
        "crashes. Pick it if you want a familiar number to compare with funds and indices.",
        presets=presets(0.35, 0.45, 0.60),
        references=[MARKOWITZ, JAGANNATHAN_MA, SKFOLIO],
    ),
    models.RiskMeasure.cvar: models.RiskMeasureInfo(
        measure=models.RiskMeasure.cvar,
        label="CVaR 95 / day",
        method="Linear program of Rockafellar & Uryasev: caps the expected loss in the tail "
        "of the historical daily returns.",
        definition="Average daily loss on the worst 5 % of days.",
        interpretation="Looks only at the bad days, so it sees crash risk that volatility "
        "averages away. A coherent risk measure (Artzner et al.). Pick it if sharp one-day "
        "losses are what you fear; it needs more history than volatility to estimate well.",
        presets=presets(0.035, 0.045, 0.06),
        references=[ROCKAFELLAR_URYASEV, ARTZNER, SKFOLIO],
    ),
    models.RiskMeasure.cdar: models.RiskMeasureInfo(
        measure=models.RiskMeasure.cdar,
        label="CDaR 95",
        method="Linear program of Chekhlov, Uryasev & Zabarankin: caps the average of the "
        "deepest drawdowns of the historical path.",
        definition="Average of the worst 5 % of drawdowns (peak-to-trough losses, in "
        "cumulative returns) over the training window.",
        interpretation="Limits how far the portfolio sinks below its peak and for how long: "
        "the loss you have to sit through without selling. Pick it if a deep slide would make "
        "you sell; it depends on the order of returns, so it is the noisiest to estimate.",
        presets=presets(0.12, 0.20, 0.30),
        references=[CHEKHLOV, SKFOLIO],
    ),
}


def infos() -> list[models.RiskMeasureInfo]:
    return list(MEASURES.values())


@dataclasses.dataclass(frozen=True)
class Limits:
    """skfolio MeanRisk's ``max_*`` arguments, in its daily units; None is no limit."""

    max_standard_deviation: float | None = None
    max_cvar: float | None = None
    max_cdar: float | None = None


def limits(cap: models.RiskCap) -> Limits:
    if cap.measure == models.RiskMeasure.volatility:
        return Limits(max_standard_deviation=cap.limit / math.sqrt(TRADING_DAYS))
    if cap.measure == models.RiskMeasure.cvar:
        return Limits(max_cvar=cap.limit)
    return Limits(max_cdar=cap.limit)


def score(returns: npt.NDArray[np.float64], measure: models.RiskMeasure) -> float:
    """A series of daily portfolio returns on ``measure``, in the cap's unit. Drawdowns are
    on cumulative (not compounded) returns, as the optimizer measures them."""
    if measure == models.RiskMeasure.volatility:
        return float(np.std(returns, ddof=1) * math.sqrt(TRADING_DAYS))
    if measure == models.RiskMeasure.cvar:
        return float(measures.cvar(returns, beta=CONFIDENCE))
    drawdowns = measures.get_drawdowns(returns, compounded=False)
    return float(measures.cdar(drawdowns, beta=CONFIDENCE))
