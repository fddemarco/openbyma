"""The portfolio rules of the weekly summary, named and explained for the Rules page.

From the "Candidate rules for Openbyma's weekly summary" table of the research report
"Evidence-based portfolio practices for a personal investor" (December 2026).
"""

from typing import Literal

import pydantic

from app import models

Section = Literal["allocation", "positions", "discipline", "fundamentals"]


class Rule(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    key: str
    name: str
    section: Section = pydantic.Field(description="Summary section that shows it")
    trigger: str
    logic: str = pydantic.Field(description="Exactly what is computed")
    evidence: str
    strength: str
    references: list[str]
    settings: list[str] = pydantic.Field(
        default_factory=list, description="Where its numbers are set"
    )


def rule(
    key: str,
    name: str,
    section: Section,
    trigger: str,
    logic: str,
    evidence: str,
    strength: str,
    references: list[str],
    settings: list[str] | None = None,
) -> Rule:
    return Rule(
        key=key,
        name=name,
        section=section,
        trigger=trigger,
        logic=logic,
        evidence=evidence,
        strength=strength,
        references=references,
        settings=settings or [],
    )


VANGUARD = "Vanguard (2010), Best practices for portfolio rebalancing"
BESSEMBINDER = "Bessembinder (2018 and follow-ups), Do stocks outperform Treasury bills?"
ODEAN = "Odean (1998), Are investors reluctant to realize their losses?, Journal of Finance"
BARBER_ODEAN = "Barber & Odean (2000), Trading is hazardous to your wealth, Journal of Finance"
BRADSHAW = (
    "Bradshaw, Brown & Huang (2013), Do sell-side analysts exhibit differential target price "
    "forecasting ability?"
)

RULES = (
    rule(
        "allocation-drift",
        "Allocation drift",
        "allocation",
        "A sleeve of the target mix is more than the band (5 points) away from its target.",
        "Each holding is valued in dollars (peso holdings at the median implied CCL of the "
        "liquid CEDEARs) and added to its sleeve; drift = sleeve weight - target. Sleeves past "
        "the band are shown in red, with the trade back to target in the review week.",
        "Annual or semiannual checks with about 5% bands kept risk near target with few trades; "
        "never rebalancing let a 60/40 mix drift to about 84% stocks.",
        "Moderate",
        [VANGUARD],
        ["Holdings page: target mix and band"],
    ),
    rule(
        "concentration-cap",
        "Concentration cap",
        "allocation",
        "A single stock above the position cap (5%) or a sector above the sector cap (25%).",
        "Weights of Argentine stocks, CEDEARs and US stocks outside the core index funds; "
        "sectors from Yahoo (the CEDEAR's US share) unless you set one on the holding.",
        "55% of US stocks lagged T-bills over 1991-2020 and 4% created all the market's gain, "
        "so a large single position is mostly an uncompensated bet. The 5% / 25% numbers are "
        "practitioner conventions, not research results.",
        "Strong (direction), convention (numbers)",
        [BESSEMBINDER, "Domian, Louton & Racine (2007), 100 stocks are not enough"],
        ["Holdings page: position cap, sector cap, core funds"],
    ),
    rule(
        "usd-and-ccl",
        "Returns in USD and CCL",
        "positions",
        "Always shown for holdings with a purchase date or price paid.",
        "Pesos return = (1 + USD return) x (1 + CCL effect) - 1. For a CEDEAR the USD return is "
        "its US share's; for an Argentine stock it is the pesos return over the change in the "
        "median implied CCL since the purchase date.",
        "A CCL jump can make a falling stock look like a gain in pesos; judge decisions on the "
        "USD part and treat the CCL part as a currency position.",
        "Strong (arithmetic)",
        ["El Cronista (Jul 2026), El costo invisible de confundir la suba del dolar con ganancia"],
    ),
    rule(
        "benchmark",
        "Benchmark comparison",
        "positions",
        "Always shown: each holding and the portfolio against the benchmark (SPY) since purchase.",
        "Benchmark return over the same dates as each holding; the portfolio figure weighs "
        "each holding by what it cost in dollars.",
        "Most professional stock pickers lag the index (85.6% of US large-cap funds over 10 "
        "years): judge picks against an index, not against zero.",
        "Strong",
        ["S&P Dow Jones Indices, SPIVA U.S. Year-End 2025"],
        ["Holdings page: benchmark"],
    ),
    rule(
        "cheapest-route",
        "Cheapest route to exposure",
        "discipline",
        "A planned CEDEAR buy whose implied CCL is more than 3% above the median.",
        "Implied CCL = pesos price x ratio / US price, against the median of the liquid "
        "CEDEARs on the latest common day.",
        "A pure cost signal: the same dollar exposure is cheaper through another CEDEAR or the "
        "dollar route.",
        "Strong (cost)",
        ["Arbitrage logic; see the Spreads page"],
        ["Holdings page: planned buys", "Summary page, Criteria: route gap"],
    ),
    rule(
        "disposition",
        "Disposition check",
        "discipline",
        "Losing holdings held longer than your median winner; gains vs losses realized this year.",
        "Winners and losers by USD return (pesos when there is none); realized results from "
        "sells with the price paid, this calendar year.",
        "Investors sell winners much more readily than losers, which lowers after-tax returns "
        "and did not improve later performance.",
        "Strong",
        [ODEAN],
        ["Holdings page: trades"],
    ),
    rule(
        "turnover",
        "Turnover meter",
        "discipline",
        "More trades or higher costs this month than the budget.",
        "Trades dated this month; costs are the fees you recorded, else the amount x the "
        "estimated cost rate.",
        "The households that traded most earned 10.0% a year against 17.1% for the market.",
        "Strong",
        [BARBER_ODEAN],
        ["Holdings page: trades per month, cost rate, monthly cost budget"],
    ),
    rule(
        "target-review",
        "Target as review, not trigger",
        "positions",
        "A holding reaches the price target you set on it.",
        "Price >= your target: the email asks whether the thesis still holds and whether the "
        "position is oversized, instead of saying sell.",
        "Only 38% of 12-month analyst targets were met at 12 months; selling winners early is "
        "the disposition effect.",
        "Strong (negative evidence on targets)",
        [BRADSHAW, ODEAN],
        ["Holdings page: target price and thesis of each holding"],
    ),
    rule(
        "consensus-haircut",
        "Haircut consensus targets",
        "positions",
        "A holding with an analyst mean target on Yahoo.",
        "Implied upside = target / US price - 1, minus the haircut (15 points).",
        "Implied returns exceeded realized ones by about 15 points on average.",
        "Moderate",
        [BRADSHAW],
        ["Summary page, Criteria: consensus haircut"],
    ),
    rule(
        "dividend-drag",
        "Dividend tax drag",
        "positions",
        "A CEDEAR or US holding yielding at least 2%.",
        "Value x yield x (US withholding + Ganancias rate): the tax on a year of dividends.",
        "Dividends suffer up to 30% US withholding with no treaty, plus Ganancias, while sale "
        "gains on CEDEARs are exempt: high yield is relatively less attractive. Rules change; "
        "confirm with a contador.",
        "Moderate (rules change)",
        ["iProfesional (Dec 2026), Bienes Personales y Ganancias", "iProUP (2024), CEDEAR"],
        ["Summary page, Criteria: dividend floor and tax rates"],
    ),
    rule(
        "trend-context",
        "Trend context, not signal",
        "positions",
        "Always shown: close above the 50-day average, above the 200-day (up), or the reverse.",
        "The trend column is context; no rule turns it into a buy or sell. The fundamentals "
        "screen is labelled a watchlist, not a buy list.",
        "Momentum and trend effects are real but come from diversified, often long-short "
        "portfolios; stop-loss rules only help when returns trend.",
        "Moderate",
        [
            "Jegadeesh & Titman (1993)",
            "Hurst, Ooi & Pedersen, A century of evidence",
            "Kaminski & Lo (2014)",
        ],
    ),
    rule(
        "calendar-discipline",
        "Calendar discipline",
        "allocation",
        "Rebalancing trades are suggested only in the first week of a review month.",
        "Outside the review week the drift is information, and new cash and dividends go to "
        "the most underweight sleeve.",
        "The 1.2-point yearly behaviour gap comes from buying and selling at the wrong times; "
        "a calendar replaces reactions to news.",
        "Moderate",
        [VANGUARD, "Morningstar (2026), Mind the Gap"],
        ["Holdings page: review months"],
    ),
)
