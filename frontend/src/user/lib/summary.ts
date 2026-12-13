/** Pure helpers for the summary template builder (no Vue, unit-tested). */
import type { SummaryCriteria, SummarySection } from "@/user/api/client";

export const SECTION_HELP: Record<SummarySection["kind"], string> = {
  alerts:
    "Alerts that fired in the last week, from the rules on the Alerts page that are set to show in the email. The weekly send checks every rule first.",
  overview: "Benchmarks (index, sector and metal ETFs) and the Merval over each horizon.",
  notable:
    "The liquid stocks that stand out by the chosen criterion; stocks that move together are shown as one group.",
  divergence:
    "Pairs that moved together before the divergence horizon and split during it, in standard deviations.",
  earnings:
    "Recent earnings with the biggest surprises, and the next ones of the most traded stocks.",
  fundamentals:
    "Each mover checked against its company profile, plus liquid stocks that pass every check and trend up.",
  spreads: "Median implied CCL and the cheapest and priciest liquid CEDEARs.",
  allocation:
    "Your holdings against the target mix: drift past the band, dollar share, caps per stock and sector, and the review calendar.",
  positions:
    "Each holding's return split into USD and CCL, against the benchmark, with trend context, target reviews, analyst targets after a haircut and dividend tax drag.",
  discipline:
    "Trades and costs this month against the budget, realized gains and losses, losers held long, and the cheapest route for planned buys.",
  strategies:
    "Every strategy replayed on your holdings over the last years, risk first (drawdown, volatility, then return and the gap to the benchmark), plus the live track of each strategy you saved and whether it broke its failure rule.",
  trends:
    "Liquid stocks above a rising 200-day average and near their 250-day high, nearest first. Context for a watchlist: the 52-week-high effect is real but small and noisy, so this is not a buy list.",
};

/** One-click alerts that follow a section's rule, offered next to the section. */
export const SECTION_ALERTS: Partial<Record<SummarySection["kind"], string[]>> = {
  alerts: [],
  overview: ["trend_down"],
  notable: ["big_fall"],
  trends: ["strong_trend"],
  positions: ["target_hit", "below_cost"],
  discipline: ["below_cost"],
};

type ThresholdKey = keyof SummaryCriteria["portfolio"];

export interface ThresholdField {
  key: ThresholdKey;
  label: string;
  help: string;
  step: number;
  /** The input shows value x 100 (fractions as percent). */
  percent: boolean;
}

export const THRESHOLD_FIELDS: ThresholdField[] = [
  {
    key: "route_max_gap",
    label: "Planned buy expensive above (% over median CCL)",
    help: "Cheapest route to exposure.",
    step: 0.5,
    percent: true,
  },
  {
    key: "dividend_min_yield",
    label: "Flag dividend yields from (%)",
    help: "Dividend tax drag; Yahoo's yield, in percent.",
    step: 0.5,
    percent: false,
  },
  {
    key: "dividend_withholding",
    label: "US withholding on dividends (%)",
    help: "30% without a tax treaty.",
    step: 1,
    percent: true,
  },
  {
    key: "dividend_local_tax",
    label: "Ganancias on dividends (%)",
    help: "Confirm the rate with a contador.",
    step: 1,
    percent: true,
  },
  {
    key: "consensus_haircut",
    label: "Analyst target haircut (points)",
    help: "Taken off the implied upside (Bradshaw et al.: about 15).",
    step: 1,
    percent: true,
  },
];

type NumberKeys = {
  [K in keyof SummaryCriteria]: SummaryCriteria[K] extends number ? K : never;
}[keyof SummaryCriteria];

export interface NumberField {
  key: NumberKeys;
  label: string;
  help: string;
  step: number;
  /** The input shows value / scale (dollar amounts in millions). */
  scale?: number;
}

export const NUMBER_FIELDS: NumberField[] = [
  {
    key: "min_dollar_volume",
    label: "Min. US dollars traded per day (millions)",
    help: "Average over 50 days; smaller stocks are left out of movers, pairs and screens.",
    step: 10,
    scale: 1e6,
  },
  {
    key: "notable_horizon",
    label: "Notable horizon (days)",
    help: "The move that makes an asset notable.",
    step: 1,
  },
  {
    key: "correlation_window",
    label: "Correlation window (days)",
    help: "Daily returns behind every correlation.",
    step: 10,
  },
  {
    key: "group_correlation",
    label: "Group movers above correlation",
    help: "0 to 1. Lower values make bigger groups.",
    step: 0.05,
  },
  {
    key: "divergence_horizon",
    label: "Divergence horizon (days)",
    help: "Over how many days the pair split.",
    step: 1,
  },
  {
    key: "divergence_correlation",
    label: "Pairs correlated at least",
    help: "Correlation before the divergence horizon.",
    step: 0.05,
  },
  {
    key: "divergence_max_correlation",
    label: "Skip pairs correlated above",
    help: "Leaves out share classes of one company (GOOG / GOOGL).",
    step: 0.01,
  },
  {
    key: "divergence_min_z",
    label: "Min. gap (standard deviations)",
    help: "How unusual the split must be.",
    step: 0.5,
  },
  {
    key: "earnings_lookback_days",
    label: "Earnings reported in the last (days)",
    help: "Calendar days.",
    step: 1,
  },
  {
    key: "earnings_ahead_days",
    label: "Earnings coming in the next (days)",
    help: "Calendar days.",
    step: 1,
  },
  {
    key: "spread_min_turnover",
    label: "Min. pesos traded per CEDEAR (millions)",
    help: "On the spreads day.",
    step: 1,
    scale: 1e6,
  },
];

export const NOTABLE_RANKS: Record<SummaryCriteria["notable_by"], string> = {
  move: "Largest move for its volatility",
  volume: "Volume surge (10 days vs 100)",
  breakout: "Closest to a 250-day high or low",
};

/** A copy of ``sections`` with the one at ``index`` moved by ``delta`` (clamped). */
export function moveItem<T>(items: T[], index: number, delta: number): T[] {
  const target = Math.min(items.length - 1, Math.max(0, index + delta));
  const copy = [...items];
  const [item] = copy.splice(index, 1);
  copy.splice(target, 0, item!);
  return copy;
}

/** "SPY, qqq  GLD" -> ["SPY", "QQQ", "GLD"]; numbers keep only positive integers. */
export function parseSymbols(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((part) => part.trim().toUpperCase())
    .filter(Boolean);
}

export function parseHorizons(text: string): number[] {
  return text
    .split(/[\s,]+/)
    .map(Number)
    .filter((value) => Number.isInteger(value) && value > 0);
}

export function readingTime(minutes: number): string {
  if (minutes < 1) return "under a minute to read";
  return `about ${Math.round(minutes)} minute${Math.round(minutes) === 1 ? "" : "s"} to read`;
}
