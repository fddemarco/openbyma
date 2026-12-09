/** Pure helpers for the Strategies pages (no Vue, unit-tested). */
import type { AssetWeight, InvestmentStrategy } from "@/lib/api/client";
import { SERIES_COLORS } from "@/lib/indicators";

export const STRENGTH: Record<InvestmentStrategy["strength"], { label: string; tone: string }> = {
  strong: { label: "Strong evidence", tone: "bg-emerald-50 text-emerald-800" },
  moderate: { label: "Moderate evidence", tone: "bg-sky-50 text-sky-800" },
  speculative: { label: "Speculative", tone: "bg-amber-50 text-amber-800" },
};

export const METRICS = [
  {
    key: "total_return",
    signed: true,
    label: "Return",
    definition: "Growth of the portfolio over the whole replay, after trading costs.",
    percent: true,
  },
  {
    key: "annual_return",
    signed: true,
    label: "Per year",
    definition: "The return as a yearly rate (compounded).",
    percent: true,
  },
  {
    key: "volatility",
    signed: false,
    label: "Volatility",
    definition: "Standard deviation of daily returns, annualized: how bumpy the ride was.",
    percent: true,
  },
  {
    key: "max_drawdown",
    signed: false,
    label: "Max. drawdown",
    definition: "The largest fall from a previous high: the worst loss you would have sat through.",
    percent: true,
  },
  {
    key: "sharpe",
    signed: false,
    label: "Return / risk",
    definition: "Yearly return divided by volatility (cash at 0%). Higher is better.",
    percent: false,
  },
  {
    key: "rebalances",
    signed: false,
    label: "Rebalances",
    definition: "How many times the rules traded back to target.",
    percent: false,
  },
  {
    key: "costs",
    signed: false,
    label: "Costs",
    definition: "Trading costs paid, as a share of the starting value.",
    percent: true,
  },
] as const;

export type MetricKey = (typeof METRICS)[number]["key"];

export function formatPercent(value: number | null | undefined, signed = true): string {
  if (value === null || value === undefined) return "-";
  const text = `${(value * 100).toFixed(1)}%`;
  return signed && value > 0 ? `+${text}` : text;
}

/** Returns are signed (+12.0%); risk, costs and counts are not. */
export function formatMetric(
  value: number | null | undefined,
  percent: boolean,
  signed = false,
): string {
  if (value === null || value === undefined) return "-";
  return percent ? formatPercent(value, signed) : value.toFixed(value % 1 === 0 ? 0 : 2);
}

/** A fixed color per strategy key, by its position in the full list (not the selection). */
export function strategyColor(key: string, keys: string[]): { color: string; dashed: boolean } {
  const index = Math.max(0, keys.indexOf(key));
  return {
    color: SERIES_COLORS[index % SERIES_COLORS.length] ?? "#2a78d6",
    dashed: index >= SERIES_COLORS.length,
  };
}

/** "SPY 60, tlt 40" -> [{SPY, 0.6}, {TLT, 0.4}]; weights in percent, the rest ignored. */
export function parseAssets(text: string): AssetWeight[] {
  return text
    .split(",")
    .map((part) => part.trim().split(/\s+/))
    .filter((pieces) => pieces.length === 2 && pieces[0])
    .map(([symbol, weight]) => ({ symbol: symbol!.toUpperCase(), weight: Number(weight) / 100 }))
    .filter((asset) => Number.isFinite(asset.weight) && asset.weight > 0);
}

export function formatAssets(assets: AssetWeight[]): string {
  return assets.map((asset) => `${asset.symbol} ${+(asset.weight * 100).toFixed(2)}`).join(", ");
}

/** "Buy and hold (copy)" -> "buy-and-hold-copy". */
export function slugify(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 41);
}

export function blankStrategy(): InvestmentStrategy {
  return {
    key: "",
    name: "",
    summary: "",
    universe: "holdings",
    assets: [],
    equal_weight: false,
    position_cap: null,
    rebalance: "calendar",
    rebalance_months: [6, 12],
    band: 0.05,
    trend_window: null,
    cost_rate: 0.006,
    strength: "moderate",
    evidence: "",
    references: [],
    builtin: false,
  };
}

/** A predefined strategy as the starting point of a new one. */
export function duplicate(strategy: InvestmentStrategy): InvestmentStrategy {
  const name = `${strategy.name} (my version)`;
  return { ...structuredClone(strategy), name, key: slugify(name), builtin: false };
}
