"""The predefined strategies, after "Evidence-based portfolio practices for a personal
investor". They can't be edited; duplicate one to change it."""

from app.strategies import spec

VANGUARD_2010 = "Vanguard (2010), Best practices for portfolio rebalancing"
DEMIGUEL_2009 = "DeMiguel, Garlappi & Uppal (2009), Optimal versus naive diversification, RFS"
LOPEZ_DE_PRADO_2016 = (
    "Lopez de Prado (2016), Building diversified portfolios that outperform out of sample, JPM"
)
QUANT_RESEARCH = "Openbyma research: Quant Python and trading championships (2026)"

BUILTIN = (
    spec.InvestmentStrategy(
        key="buy-and-hold",
        name="Buy and hold",
        summary="Keep today's holdings and never trade: the baseline every other rule must beat.",
        rebalance=spec.Rebalance.never,
        strength="strong",
        evidence=(
            "Trading less is the best-documented advice for private investors: the 20% of "
            "households who traded most earned 10.0% a year against 17.1% for the market. "
            "Without rebalancing, though, weights drift: a 60/40 mix drifted to about 84% "
            "stocks over 1926-2009, with more volatility than intended."
        ),
        references=[
            "Barber & Odean (2000), Trading is hazardous to your wealth, Journal of Finance",
            VANGUARD_2010,
        ],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="calendar-rebalance",
        name="Calendar rebalance (twice a year)",
        summary="Back to today's weights on the first trading day of June and December.",
        rebalance=spec.Rebalance.calendar,
        rebalance_months=[6, 12],
        strength="moderate",
        evidence=(
            "Monthly, quarterly and annual rebalancing gave statistically similar risk-adjusted "
            "returns over 1926-2009, while trades grew with frequency (1,008 monthly vs 83 "
            "annually). Rebalancing controls risk; it is not meant to add return."
        ),
        references=[VANGUARD_2010],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="band-rebalance",
        name="5-point band rebalance",
        summary="Checked monthly; trades only when a weight is 5 points away from its target.",
        rebalance=spec.Rebalance.band,
        band=0.05,
        strength="moderate",
        evidence=(
            "Vanguard's recommended compromise: monitor regularly, trade only past a band of "
            "about 5 points. It keeps the risk close to target with few trades."
        ),
        references=[VANGUARD_2010],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="equal-weight-capped",
        name="Equal weight with a 25% cap",
        summary="Same weight for every holding (1/N), at most 25% each, rebalanced quarterly.",
        equal_weight=True,
        position_cap=0.25,
        rebalance=spec.Rebalance.calendar,
        rebalance_months=[3, 6, 9, 12],
        strength="strong",
        evidence=(
            "1/N beat 14 optimised models out of sample; mean-variance needs about 3,000 "
            "months of data for 25 assets to win. Equal weights avoid estimating returns."
        ),
        references=[DEMIGUEL_2009],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="trend-filter-200",
        name="200-day trend filter (speculative)",
        summary="Monthly: hold an asset only while it closes above its 200-day average.",
        rebalance=spec.Rebalance.calendar,
        rebalance_months=list(range(1, 13)),
        trend_window=200,
        strength="speculative",
        evidence=(
            "Trend following across asset classes was profitable in simulations back to 1880, "
            "and momentum persists for months. But stop-loss style rules only help when "
            "returns trend and cost money in random markets; on single stocks the evidence is "
            "weaker than on diversified portfolios. Shown for comparison, not as advice."
        ),
        references=[
            "Hurst, Ooi & Pedersen, A century of evidence on trend-following investing",
            "Kaminski & Lo (2014), When do stop-loss rules stop losses?",
            "Jegadeesh & Titman (1993), Returns to buying winners and selling losers",
        ],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="inverse-volatility",
        name="Inverse volatility (quarterly)",
        summary="Calmer holdings weigh more: shares proportional to 1 / volatility, capped at "
        "25%, reset quarterly.",
        weighting=spec.Weighting.inverse_volatility,
        risk_window=252,
        position_cap=0.25,
        rebalance=spec.Rebalance.calendar,
        rebalance_months=[3, 6, 9, 12],
        strength="moderate",
        evidence=(
            "Risk-based weights need no forecast of returns, so they avoid the estimation "
            "error that sinks optimisers. They spread risk more evenly than 1/N when holdings "
            "differ a lot in volatility, but their edge over 1/N in long-only stock "
            "portfolios is small and depends on the period."
        ),
        references=[DEMIGUEL_2009, QUANT_RESEARCH],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="hierarchical-risk-parity",
        name="Hierarchical risk parity (quarterly)",
        summary="Groups holdings that move together, splits risk between the groups, capped "
        "at 25%, reset quarterly.",
        weighting=spec.Weighting.hrp,
        risk_window=252,
        position_cap=0.25,
        rebalance=spec.Rebalance.calendar,
        rebalance_months=[3, 6, 9, 12],
        strength="moderate",
        evidence=(
            "HRP was designed to beat minimum variance and inverse volatility out of sample "
            "without inverting a noisy covariance matrix. It keeps a cluster of similar "
            "stocks (several US tech CEDEARs, say) from dominating. Evidence comes mostly "
            "from simulations and the author's tests; independent tests find modest gains."
        ),
        references=[LOPEZ_DE_PRADO_2016, QUANT_RESEARCH],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="volatility-target-12",
        name="12% volatility target (speculative)",
        summary="Monthly: scale holdings down to about 12% annual volatility, the rest in cash.",
        target_volatility=0.12,
        volatility_window=63,
        rebalance=spec.Rebalance.calendar,
        rebalance_months=list(range(1, 13)),
        strength="speculative",
        evidence=(
            "Cutting exposure when recent volatility is high lowered tail risk for equity "
            "portfolios, and an early study found higher risk-adjusted returns. Later tests "
            "found the return gain does not hold out of sample; it is a risk tool, not a "
            "return tool. Cash earns nothing in this replay, a real cost."
        ),
        references=[
            "Moreira & Muir (2017), Volatility-managed portfolios, Journal of Finance",
            "Harvey et al. (2018), The impact of volatility targeting, JPM",
            "Cederburg et al. (2020), On the performance of volatility-managed portfolios, JFE",
        ],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="dual-momentum",
        name="Dual momentum rotation (speculative)",
        summary="Monthly: hold the one ETF of SPY, EFA, EEM and IEF with the best 12-month "
        "return, or cash if it fell.",
        universe=spec.Universe.custom,
        assets=[
            spec.AssetWeight(symbol="SPY", weight=0.25),
            spec.AssetWeight(symbol="EFA", weight=0.25),
            spec.AssetWeight(symbol="EEM", weight=0.25),
            spec.AssetWeight(symbol="IEF", weight=0.25),
        ],
        momentum_top=1,
        momentum_window=252,
        rebalance=spec.Rebalance.calendar,
        rebalance_months=list(range(1, 13)),
        strength="speculative",
        evidence=(
            "The most popular retail quant rule. Its published 1974-2013 backtest beat world "
            "stocks with smaller drawdowns, but results after publication have been weak, "
            "and a 2026 review found a SPY/EFA variant behind a plain 60/40 mix. Expect "
            "whipsaws and more trades (and CCL costs) than buy and hold."
        ),
        references=[
            "Antonacci (2014), Dual Momentum Investing",
            "Jegadeesh & Titman (1993), Returns to buying winners and selling losers",
            QUANT_RESEARCH,
        ],
        builtin=True,
    ),
    spec.InvestmentStrategy(
        key="core-satellite-blend",
        name="Blend: rebalanced core with two satellites",
        summary="50% calendar rebalance, 25% inverse volatility, 25% 200-day trend filter; "
        "reset to those shares every December.",
        universe=spec.Universe.blend,
        components=[
            spec.ComponentWeight(key="calendar-rebalance", weight=0.5),
            spec.ComponentWeight(key="inverse-volatility", weight=0.25),
            spec.ComponentWeight(key="trend-filter-200", weight=0.25),
        ],
        rebalance=spec.Rebalance.calendar,
        rebalance_months=[12],
        strength="moderate",
        evidence=(
            "Forecasting and trading competitions (M6, Numerai) found that combining weakly "
            "related approaches is more reliable than picking the best one; the M6's best "
            "investors diversified with similar weights. A blend also caps how much a "
            "speculative rule can cost."
        ),
        references=[
            "Makridakis et al. (2025), The M6 forecasting competition, IJF",
            QUANT_RESEARCH,
        ],
        builtin=True,
    ),
)

BUILTIN_KEYS = frozenset(strategy.key for strategy in BUILTIN)
