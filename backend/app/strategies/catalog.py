"""The predefined strategies, after "Evidence-based portfolio practices for a personal
investor". They can't be edited; duplicate one to change it."""

from app.strategies import spec

VANGUARD_2010 = "Vanguard (2010), Best practices for portfolio rebalancing"
DEMIGUEL_2009 = "DeMiguel, Garlappi & Uppal (2009), Optimal versus naive diversification, RFS"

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
)

BUILTIN_KEYS = frozenset(strategy.key for strategy in BUILTIN)
