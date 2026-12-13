/** Pure helpers for the Strategies pages (no Vue, unit-tested). */
import type {
  AssetWeight,
  BacktestConfidence,
  BacktestMetrics,
  ComponentWeight,
  GridResult,
  InvestmentStrategy,
  PeriodReturn,
  StrategyBacktest,
  SweepParameter,
  Weighting,
} from "@/user/api/client";
import type { TopLevelSpec } from "vega-lite";
import { SERIES_COLORS } from "@/user/lib/indicators";
import type { ChartPalette } from "@/lib/theme";

export const STRENGTH: Record<InvestmentStrategy["strength"], { label: string; tone: string }> = {
  strong: { label: "Strong evidence", tone: "bg-ok-soft text-ok" },
  moderate: { label: "Moderate evidence", tone: "bg-info-soft text-info" },
  speculative: { label: "Speculative", tone: "bg-warn-soft text-warn" },
};

interface MetricInfo {
  key: keyof BacktestMetrics;
  label: string;
  definition: string;
  percent: boolean;
  signed: boolean;
}

/** Risk first: backtest volatility and drawdown carried over to live results far better than
 * backtest returns did (888 Quantopian algorithms, Wiecki et al. 2016). */
export const METRICS = [
  {
    key: "max_drawdown",
    signed: false,
    label: "Max. drawdown",
    definition: "The largest fall from a previous high: the worst loss you would have sat through.",
    percent: true,
  },
  {
    key: "worst_12_months",
    signed: true,
    label: "Worst 12 months",
    definition: "The worst return over any 252 trading days of the replay.",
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
    key: "annual_return",
    signed: true,
    label: "Per year",
    definition: "The return as a yearly rate (compounded), after trading costs.",
    percent: true,
  },
  {
    key: "sharpe",
    signed: false,
    label: "Return / risk",
    definition:
      "Yearly return divided by volatility (Sharpe ratio, cash at 0%). Past values predict future ones poorly: see the luck-adjusted figure.",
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
] as const satisfies readonly MetricInfo[];

/** The rest of the tearsheet, on the detail page. */
export const MORE_METRICS = [
  {
    key: "total_return",
    signed: true,
    label: "Total return",
    definition: "Growth of the portfolio over the whole replay, after trading costs.",
    percent: true,
  },
  {
    key: "worst_year",
    signed: true,
    label: "Worst calendar year",
    definition: "The worst return of a complete calendar year in the replay.",
    percent: true,
  },
  {
    key: "longest_drawdown_days",
    signed: false,
    label: "Longest under water",
    definition: "Most trading days spent below a previous high before recovering.",
    percent: false,
  },
  {
    key: "sortino",
    signed: false,
    label: "Sortino",
    definition: "Yearly return divided by the volatility of falling days only.",
    percent: false,
  },
  {
    key: "calmar",
    signed: false,
    label: "Calmar",
    definition: "Yearly return divided by the max. drawdown.",
    percent: false,
  },
  {
    key: "turnover",
    signed: false,
    label: "Turnover / year",
    definition:
      "One-way: what was sold (which equals what was bought) per year, as a share of the portfolio. Switching everything from one asset to another once a year is 100%.",
    percent: true,
  },
] as const satisfies readonly MetricInfo[];

export type MetricKey = keyof BacktestMetrics;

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
    components: [],
    weighting: "given",
    risk_window: 252,
    momentum_top: null,
    momentum_window: 252,
    momentum_skip: 0,
    target_volatility: null,
    volatility_window: 63,
    position_cap: null,
    rebalance: "calendar",
    rebalance_months: [6, 12],
    band: 0.05,
    trend_window: null,
    cost_rate: 0.006,
    failure_drawdown: null,
    failure_lag: null,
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

export const WEIGHTING: Record<Weighting, string> = {
  given: "As listed (or by value)",
  equal: "Equal (1/N)",
  inverse_volatility: "Inverse volatility",
  hrp: "Hierarchical risk parity",
};

export const PARAMETERS: Record<SweepParameter, { label: string; percent: boolean }> = {
  trend_window: { label: "Trend filter (days)", percent: false },
  band: { label: "Band", percent: true },
  position_cap: { label: "Cap per asset", percent: true },
  momentum_top: { label: "Assets held by momentum", percent: false },
  momentum_window: { label: "Momentum window (days)", percent: false },
  target_volatility: { label: "Volatility target", percent: true },
  volatility_window: { label: "Volatility window (days)", percent: false },
  risk_window: { label: "Risk window (days)", percent: false },
};

/** The rules a strategy uses, which a robustness sweep can vary (as the API's parameters()). */
export function sweepable(strategy: InvestmentStrategy): SweepParameter[] {
  const found: SweepParameter[] = [];
  if (strategy.trend_window) found.push("trend_window");
  if (strategy.rebalance === "band") found.push("band");
  if (strategy.position_cap) found.push("position_cap");
  if (strategy.momentum_top) found.push("momentum_top", "momentum_window");
  if (strategy.target_volatility) found.push("target_volatility", "volatility_window");
  if (strategy.weighting === "inverse_volatility" || strategy.weighting === "hrp")
    found.push("risk_window");
  return found;
}

export function formatParameter(parameter: SweepParameter, value: number): string {
  return PARAMETERS[parameter].percent ? `${+(value * 100).toFixed(1)}%` : String(value);
}

/** "calendar-rebalance 50, trend-filter-200 50" -> components with weights in percent. */
export function parseComponents(text: string): ComponentWeight[] {
  return parseAssets(text).map((asset) => ({
    key: asset.symbol.toLowerCase(),
    weight: asset.weight,
  }));
}

export function formatComponents(components: ComponentWeight[]): string {
  return components.map((part) => `${part.key} ${+(part.weight * 100).toFixed(2)}`).join(", ");
}

export interface MonthRow {
  year: number;
  months: (number | null)[];
  total: number;
}

/** Monthly returns as a year x month grid, with each year's compounded total. */
export function monthlyTable(monthly: PeriodReturn[]): MonthRow[] {
  const rows = new Map<number, MonthRow>();
  for (const entry of monthly) {
    const row = rows.get(entry.year) ?? {
      year: entry.year,
      months: Array<number | null>(12).fill(null),
      total: 0,
    };
    row.months[entry.month - 1] = entry.value;
    row.total = (1 + row.total) * (1 + entry.value) - 1;
    rows.set(entry.year, row);
  }
  return [...rows.values()].sort((a, b) => b.year - a.year);
}

/** Background for a return cell: the gain or loss mark token, stronger with size (capped at
 * 10%), mixed into transparent so it works on both themes. */
export function returnTone(value: number | null): string {
  if (value === null) return "transparent";
  const share = Math.round(Math.min(Math.abs(value) / 0.1, 1) * 45 + 5);
  const mark = value >= 0 ? "--obm-gain-mark" : "--obm-loss-mark";
  return `color-mix(in srgb, var(${mark}) ${share}%, transparent)`;
}

/** "82% likely real after 14 variants tried" in words, with a tone. */
export function confidenceText(confidence: BacktestConfidence | null | undefined): {
  text: string;
  tone: string;
} {
  if (!confidence) return { text: "-", tone: "text-ink-2" };
  const percent = Math.round(confidence.deflated_sharpe * 100);
  const tone =
    confidence.deflated_sharpe >= 0.95
      ? "text-ok"
      : confidence.deflated_sharpe >= 0.5
        ? "text-ink"
        : "text-warn";
  return { text: `${percent}%`, tone };
}

export type RankBy = "max_drawdown" | "volatility" | "annual_return" | "deflated_sharpe";

export const RANKINGS: Record<RankBy, string> = {
  max_drawdown: "Smallest drawdown",
  volatility: "Lowest volatility",
  deflated_sharpe: "Most likely real (deflated Sharpe)",
  annual_return: "Highest return (least reliable)",
};

/** Results with metrics first, best first by the chosen measure; no-result rows last. */
export function rank(results: StrategyBacktest[], by: RankBy): StrategyBacktest[] {
  const score = (result: StrategyBacktest): number | null => {
    if (!result.metrics) return null;
    switch (by) {
      case "max_drawdown":
        return result.metrics.max_drawdown;
      case "volatility":
        return -result.metrics.volatility;
      case "annual_return":
        return result.metrics.annual_return;
      case "deflated_sharpe":
        return result.confidence?.deflated_sharpe ?? null;
    }
  };
  return [...results].sort((a, b) => {
    const left = score(a);
    const right = score(b);
    if (left === null) return right === null ? 0 : 1;
    if (right === null) return -1;
    return right - left;
  });
}

/** The 2-D sweep as a heatmap: Sharpe ratio per pair of values, the chosen pair outlined. */
export function gridSpec(result: GridResult, palette: ChartPalette): TopLevelSpec {
  const rowLabels = result.row_values.map((value) => formatParameter(result.rows, value));
  const columnLabels = result.column_values.map((value) => formatParameter(result.columns, value));
  const values = result.cells.map((cell) => ({
    row: formatParameter(result.rows, cell.row_value),
    column: formatParameter(result.columns, cell.column_value),
    sharpe: cell.sharpe,
    annual_return: cell.annual_return,
    max_drawdown: cell.max_drawdown,
    chosen: cell.chosen,
    label: cell.sharpe === null ? "-" : cell.sharpe.toFixed(2),
  }));
  const x = {
    field: "column",
    type: "ordinal",
    sort: columnLabels,
    title: PARAMETERS[result.columns].label,
    axis: { labelAngle: 0 },
  } as const;
  const y = {
    field: "row",
    type: "ordinal",
    sort: rowLabels,
    title: PARAMETERS[result.rows].label,
  } as const;
  // Symmetric around zero, so a grid of gains stays on the gain side of the colors.
  const reach = Math.max(0.01, ...result.cells.map((cell) => Math.abs(cell.sharpe ?? 0)));
  return {
    data: { values },
    encoding: { x, y },
    layer: [
      {
        mark: { type: "rect" },
        encoding: {
          color: {
            field: "sharpe",
            type: "quantitative",
            title: "Return / risk",
            scale: {
              domain: [-reach, 0, reach],
              range: [palette.down, palette.surface, palette.up],
            },
          },
          tooltip: [
            { field: "row", type: "ordinal", title: PARAMETERS[result.rows].label },
            { field: "column", type: "ordinal", title: PARAMETERS[result.columns].label },
            { field: "sharpe", type: "quantitative", title: "Return / risk", format: ".2f" },
            { field: "annual_return", type: "quantitative", title: "Per year", format: ".1%" },
            { field: "max_drawdown", type: "quantitative", title: "Max. drawdown", format: ".1%" },
          ],
        },
      },
      {
        transform: [{ filter: "datum.chosen" }],
        mark: { type: "rect", fill: null, stroke: palette.textStrong, strokeWidth: 2 },
      },
      {
        mark: { type: "text", fontSize: 11 },
        encoding: {
          text: { field: "label", type: "nominal" },
          color: { value: palette.textStrong },
        },
      },
    ],
  } as TopLevelSpec;
}
