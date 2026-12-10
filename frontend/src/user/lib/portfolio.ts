import type { LocationQuery } from "vue-router";
import type { PortfolioRequest, Strategy, StrategyResult, UniverseFilter } from "@/user/api/client";
import { SERIES_COLORS } from "@/user/lib/indicators";

export const STRATEGY_ORDER: Strategy[] = [
  "equal_weight",
  "inverse_volatility",
  "min_variance",
  "max_sharpe",
  "min_cvar",
  "risk_parity",
  "max_diversification",
  "hrp",
  "herc",
];

export const PANEL_CHOICES = ["leading-equity", "general-equity", "cedears", "etf"];
export const CURRENCY_CHOICES = ["ARS", "USD", "EXT"];

/** The form's state; every field round-trips through the URL query. */
export interface PortfolioForm {
  panels: string[];
  currencies: string[];
  lookbackBars: number;
  minAvgTurnover: number;
  minTradedShare: number;
  maxAssets: number;
  strategies: Strategy[];
  trainBars: number;
  testBars: number;
  maxWeight: number;
}

export const DEFAULT_FORM: PortfolioForm = {
  panels: ["leading-equity", "general-equity"],
  currencies: ["ARS"],
  lookbackBars: 120,
  minAvgTurnover: 50_000_000,
  minTradedShare: 0.95,
  maxAssets: 25,
  strategies: [...STRATEGY_ORDER],
  trainBars: 120,
  testBars: 20,
  maxWeight: 0.25,
};

const NUMBER_KEYS = {
  lookbackBars: "lookback",
  minAvgTurnover: "min_turnover",
  minTradedShare: "min_traded",
  maxAssets: "max_assets",
  trainBars: "train",
  testBars: "test",
  maxWeight: "max_weight",
} as const;

function list(value: unknown, fallback: string[]): string[] {
  return typeof value === "string" ? value.split(",").filter(Boolean) : fallback;
}

export function formFromQuery(query: LocationQuery): PortfolioForm {
  const form: PortfolioForm = {
    ...DEFAULT_FORM,
    panels: list(query.panels, DEFAULT_FORM.panels),
    currencies: list(query.currencies, DEFAULT_FORM.currencies),
    strategies: list(query.strategies, DEFAULT_FORM.strategies).filter((item): item is Strategy =>
      STRATEGY_ORDER.includes(item as Strategy),
    ),
  };
  for (const [field, key] of Object.entries(NUMBER_KEYS) as [keyof typeof NUMBER_KEYS, string][]) {
    const value = Number(query[key]);
    if (query[key] !== undefined && Number.isFinite(value)) form[field] = value;
  }
  return form;
}

/** Only the fields that differ from the defaults, so shared links stay short. */
export function queryFromForm(form: PortfolioForm): Record<string, string> {
  const query: Record<string, string> = {};
  const lists = { panels: form.panels, currencies: form.currencies, strategies: form.strategies };
  for (const [key, values] of Object.entries(lists)) {
    if (values.join(",") !== DEFAULT_FORM[key as keyof typeof lists].join(","))
      query[key] = values.join(",");
  }
  for (const [field, key] of Object.entries(NUMBER_KEYS) as [keyof typeof NUMBER_KEYS, string][]) {
    if (form[field] !== DEFAULT_FORM[field]) query[key] = String(form[field]);
  }
  return query;
}

export function universeFromForm(form: PortfolioForm): UniverseFilter {
  return {
    settlement: "24HS",
    panels: form.panels,
    currencies: form.currencies,
    lookback_bars: form.lookbackBars,
    min_avg_turnover: form.minAvgTurnover,
    min_traded_share: form.minTradedShare,
    max_assets: form.maxAssets,
  };
}

export function requestFromForm(form: PortfolioForm): PortfolioRequest {
  return {
    universe: universeFromForm(form),
    strategies: form.strategies,
    train_bars: form.trainBars,
    test_bars: form.testBars,
    max_weight: form.maxWeight,
    benchmark: "M",
  };
}

/** Line style per strategy: the eight categorical hues in order; the ninth reuses the first
 * hue dashed, so identity never relies on a cycled color alone. */
export function strategyStyle(strategy: Strategy): { color: string; dashed: boolean } {
  const index = STRATEGY_ORDER.indexOf(strategy);
  return {
    color: SERIES_COLORS[index % SERIES_COLORS.length] ?? "#2a78d6",
    dashed: index >= SERIES_COLORS.length,
  };
}

export type MetricKey = keyof NonNullable<StrategyResult["metrics"]>;

export interface MetricInfo {
  key: MetricKey;
  label: string;
  definition: string;
  interpretation: string;
  percent: boolean;
  higherIsBetter: boolean;
}

export const METRICS: MetricInfo[] = [
  {
    key: "total_return",
    label: "Total return",
    definition: "Growth over the out-of-sample period, rebalancing at every fold.",
    interpretation: "What 1 invested at the start became, minus 1. In ARS, inflation lifts it.",
    percent: true,
    higherIsBetter: true,
  },
  {
    key: "annualized_return",
    label: "Return / yr",
    definition: "Average daily return × 252.",
    interpretation: "The yearly pace of the backtest; compare across strategies, not to deposits.",
    percent: true,
    higherIsBetter: true,
  },
  {
    key: "annualized_volatility",
    label: "Volatility / yr",
    definition: "Standard deviation of daily returns, annualized.",
    interpretation: "How bumpy the ride was; lower is calmer.",
    percent: true,
    higherIsBetter: false,
  },
  {
    key: "sharpe",
    label: "Sharpe",
    definition: "Annualized return over annualized volatility (risk-free rate 0).",
    interpretation: "Return per unit of risk: the main way to rank strategies. Above 1 is good.",
    percent: false,
    higherIsBetter: true,
  },
  {
    key: "sortino",
    label: "Sortino",
    definition: "Like Sharpe, but only downside volatility counts as risk.",
    interpretation: "Higher is better; favours strategies whose swings are mostly upward.",
    percent: false,
    higherIsBetter: true,
  },
  {
    key: "max_drawdown",
    label: "Max drawdown",
    definition: "The largest peak-to-trough loss of the backtest.",
    interpretation: "The worst loss you would have sat through; lower is better.",
    percent: true,
    higherIsBetter: false,
  },
  {
    key: "cvar_95",
    label: "CVaR 95",
    definition: "Average daily loss on the worst 5 % of days.",
    interpretation: "How bad the bad days were; lower is better.",
    percent: true,
    higherIsBetter: false,
  },
  {
    key: "calmar",
    label: "Calmar",
    definition: "Annualized return over max drawdown.",
    interpretation: "Return per unit of worst loss; higher is better.",
    percent: false,
    higherIsBetter: true,
  },
];

/** The strategy with the best value of a metric, for the ★ marker. */
export function bestStrategy(results: StrategyResult[], metric: MetricInfo): Strategy | null {
  let best: StrategyResult | null = null;
  for (const result of results) {
    const value = result.metrics?.[metric.key];
    if (value === null || value === undefined) continue;
    const bestValue = best?.metrics?.[metric.key];
    if (
      bestValue === null ||
      bestValue === undefined ||
      (metric.higherIsBetter ? value > bestValue : value < bestValue)
    )
      best = result;
  }
  return best?.strategy ?? null;
}

/** Tickers held by any strategy, by their largest weight. */
export function heldTickers(results: StrategyResult[]): string[] {
  const largest = new Map<string, number>();
  for (const result of results)
    for (const { symbol, weight } of result.weights)
      largest.set(symbol, Math.max(weight, largest.get(symbol) ?? 0));
  return [...largest.entries()].sort((left, right) => right[1] - left[1]).map(([symbol]) => symbol);
}

export function weightOf(result: StrategyResult, symbol: string): number | null {
  return result.weights.find((weight) => weight.symbol === symbol)?.weight ?? null;
}

export interface PartialWindow {
  start: string;
  end: string;
  days: number;
}

/** The last days too few for a whole rebalance window (the same for every strategy). */
export function partialWindow(results: StrategyResult[]): PartialWindow | null {
  const partial = results.find((result) => result.partial_equity.length)?.partial_equity ?? [];
  const first = partial[0];
  const last = partial.at(-1);
  if (!first || !last) return null;
  return { start: first.trade_date, end: last.trade_date, days: partial.length };
}
