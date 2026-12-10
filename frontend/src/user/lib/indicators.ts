import type {
  Family,
  IndicatorBar,
  Kind,
  IndicatorInfo,
  TrendRegime,
  VolatilityRegime,
} from "@/user/api/client";
import { formatCompact } from "@/lib/calendar";
import { CHART_PALETTES, SERIES_LIGHT } from "@/lib/theme";

export const FAMILY_LABELS: Record<Family, string> = {
  trend: "Trend",
  momentum: "Momentum",
  volatility: "Volatility",
  volume: "Volume",
  mean_reversion: "Mean reversion",
  regime: "Regime",
  relative: "Relative",
  risk: "Risk",
  econometrics: "Econometrics",
  patterns: "Patterns",
  signals: "Signal counts",
};

export const KIND_LABELS: Record<Kind, string> = {
  overlay: "Price overlay",
  bounded_oscillator: "Bounded oscillator",
  oscillator: "Oscillator",
  statistic: "Statistic",
  test: "Statistical test",
  label: "Label",
};

const GROUP_LABELS: Record<string, string> = {
  macd: "MACD",
  adx: "ADX / DI",
  aroon: "Aroon",
  stoch: "Stochastic",
  bollinger: "Bollinger bands",
  keltner: "Keltner channel",
  donchian: "Donchian channel",
  ichimoku: "Ichimoku",
  volatility: "Volatility",
};

/** Ichimoku spans are plotted this many bars ahead of the bar they are computed on. */
export const ICHIMOKU_SHIFT = 26;
const SHIFTED = new Set(["senkou_a", "senkou_b"]);

/**
 * Categorical series colors in fixed order, as light-mode hex. Charts pass them through
 * `themedColor` from `@/lib/theme`, which swaps in the dark step of the same slot.
 */
export const SERIES_COLORS: readonly string[] = SERIES_LIGHT;
export const UP_COLOR = CHART_PALETTES.light.up;
export const DOWN_COLOR = CHART_PALETTES.light.down;

/** One chart choice: a single column, or the columns of a catalog group drawn together. */
export interface Study {
  id: string;
  label: string;
  pane: "price" | "separate";
  family: Family;
  columns: IndicatorInfo[];
}

export function studies(catalog: IndicatorInfo[]): Study[] {
  const byId = new Map<string, Study>();
  for (const info of catalog) {
    if (info.pane === "none") continue;
    const id = info.group ?? info.column;
    const study = byId.get(id);
    if (study) study.columns.push(info);
    else
      byId.set(id, {
        id,
        label: info.group ? (GROUP_LABELS[info.group] ?? info.group) : info.label,
        pane: info.pane,
        family: info.family,
        columns: [info],
      });
  }
  return [...byId.values()];
}

export function groupByFamily(catalog: IndicatorInfo[]): [Family, IndicatorInfo[]][] {
  const groups = new Map<Family, IndicatorInfo[]>();
  for (const info of catalog) {
    const list = groups.get(info.family) ?? [];
    list.push(info);
    groups.set(info.family, list);
  }
  return [...groups.entries()];
}

export type Cell = number | string | null;

export function valueOf(bar: IndicatorBar, column: string): Cell {
  const value = (bar as unknown as Record<string, unknown>)[column];
  return typeof value === "number" || typeof value === "string" ? value : null;
}

/** An indicator value for display: percents for fractions, compact for large numbers. */
export function formatValue(value: Cell, info?: Pick<IndicatorInfo, "percent">): string {
  if (value === null) return "—";
  if (typeof value === "string") return value;
  if (Number.isNaN(value)) return "—";
  if (info?.percent) return `${(value * 100).toFixed(1)}%`;
  const magnitude = Math.abs(value);
  if (magnitude >= 100_000) return formatCompact(value);
  if (magnitude >= 100) return value.toFixed(1);
  if (magnitude >= 1) return value.toFixed(2);
  return value.toFixed(3);
}

export interface Point {
  time: string;
  value: number;
}

/** ISO weekdays after ``last`` (plotting room for the shifted Ichimoku spans). */
export function weekdaysAfter(last: string, count: number): string[] {
  const days: string[] = [];
  const day = new Date(`${last}T00:00:00Z`);
  while (days.length < count) {
    day.setUTCDate(day.getUTCDate() + 1);
    const weekday = day.getUTCDay();
    if (weekday !== 0 && weekday !== 6) days.push(day.toISOString().slice(0, 10));
  }
  return days;
}

/** Chart points of one column, nulls dropped; Ichimoku spans shifted ``ICHIMOKU_SHIFT`` bars ahead. */
export function seriesPoints(bars: IndicatorBar[], column: string): Point[] {
  const shift = SHIFTED.has(column) ? ICHIMOKU_SHIFT : 0;
  const times = bars.map((bar) => bar.trade_date);
  const last = times.at(-1);
  if (shift && last) times.push(...weekdaysAfter(last, shift));
  const points: Point[] = [];
  bars.forEach((bar, index) => {
    const value = valueOf(bar, column);
    const time = times[index + shift];
    if (typeof value === "number" && time) points.push({ time, value });
  });
  return points;
}

export interface PatternMarker {
  time: string;
  bullish: boolean;
  text: string;
}

/** One marker per bar where candlestick patterns fired, on the side of the net score. */
export function patternMarkers(bars: IndicatorBar[]): PatternMarker[] {
  return bars.flatMap((bar) => {
    if (!bar.cdl_bullish && !bar.cdl_bearish) return [];
    const score = bar.cdl_score ?? 0;
    if (score === 0) return [];
    const names = [bar.cdl_bullish, bar.cdl_bearish].filter(Boolean).join(" · ");
    return [{ time: bar.trade_date, bullish: score > 0, text: names }];
  });
}

export const TREND_BADGES: Record<TrendRegime, { icon: string; text: string; tone: string }> = {
  uptrend: { icon: "\u25b2", text: "Uptrend", tone: "text-gain" },
  downtrend: { icon: "\u25bc", text: "Downtrend", tone: "text-loss" },
  range: { icon: "\u2194", text: "Range", tone: "text-ink-2" },
};

export const VOLATILITY_BADGES: Record<VolatilityRegime, { icon: string; text: string }> = {
  low: { icon: "○", text: "Low vol" },
  normal: { icon: "◐", text: "Normal vol" },
  high: { icon: "●", text: "High vol" },
};

/** Comma-separated list from a route query value. */
export function parseList(value: unknown, fallback: string[]): string[] {
  if (typeof value !== "string") return fallback;
  return value.split(",").filter(Boolean);
}

export function serializeList(values: string[]): string {
  return values.join(",");
}

/** Sorts nullable cells: nulls last in both directions. */
export function compareCells(left: Cell, right: Cell, descending: boolean): number {
  if (left === null && right === null) return 0;
  if (left === null) return 1;
  if (right === null) return -1;
  const order =
    typeof left === "number" && typeof right === "number"
      ? left - right
      : String(left).localeCompare(String(right));
  return descending ? -order : order;
}
