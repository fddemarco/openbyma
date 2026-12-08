/** Pure helpers for the summary template builder (no Vue, unit-tested). */
import type { SummaryCriteria, SummarySection } from "@/lib/api/client";

export const SECTION_HELP: Record<SummarySection["kind"], string> = {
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
};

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
