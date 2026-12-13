import type { TopLevelSpec } from "vega-lite";
import type {
  CompareCurrency,
  CorrelationCell,
  FundamentalMetric,
  FundamentalSnapshot,
  IndicatorBar,
  IndicatorInfo,
} from "@/user/api/client";
import { formatCompact, formatPct } from "@/lib/calendar";
import { formatValue, valueOf } from "@/user/lib/indicators";
import { chartPalette, type ThemeName } from "@/lib/theme";

export const MAX_SYMBOLS = 6;
export const DEFAULT_DAYS = 365;
export const DEFAULT_INDICATOR = "rsi_14";
export const DEFAULT_WINDOW = 60;
export const RANGES: { days: number; label: string }[] = [
  { days: 90, label: "3 months" },
  { days: 180, label: "6 months" },
  { days: 365, label: "1 year" },
  { days: 730, label: "2 years" },
  { days: 1825, label: "5 years" },
];
export const WINDOWS = [20, 60, 120];
export const CURRENCIES: { value: CompareCurrency; label: string }[] = [
  { value: "ARS", label: "Pesos" },
  { value: "USD", label: "Dollars (MEP)" },
];

/** Tickers from the `symbols` query value: upper case, no blanks or repeats, at most six. */
export function parseSymbols(value: unknown): string[] {
  if (typeof value !== "string") return [];
  const symbols = value
    .split(",")
    .map((symbol) => symbol.trim().toUpperCase())
    .filter(Boolean);
  return [...new Set(symbols)].slice(0, MAX_SYMBOLS);
}

export function serializeSymbols(symbols: string[]): string | undefined {
  return symbols.length ? symbols.join(",") : undefined;
}

/** A positive whole number from a query value, or the fallback. */
export function parseCount(value: unknown, fallback: number, allowed?: number[]): number {
  const count = Number(value);
  if (!Number.isInteger(count) || count <= 0) return fallback;
  return allowed && !allowed.includes(count) ? fallback : count;
}

export function parseCurrency(value: unknown): CompareCurrency {
  return value === "USD" ? "USD" : "ARS";
}

/**
 * A color slot per ticker that stays put while the selection changes: a ticker keeps the
 * slot it had, and a new one takes the lowest free slot. Slots past the palette wrap.
 */
export function colorSlots(
  symbols: string[],
  previous: Record<string, number> = {},
): Record<string, number> {
  const slots: Record<string, number> = {};
  const taken = new Set<number>();
  for (const symbol of symbols) {
    const slot = previous[symbol];
    if (slot !== undefined && !taken.has(slot)) {
      slots[symbol] = slot;
      taken.add(slot);
    }
  }
  for (const symbol of symbols) {
    if (slots[symbol] !== undefined) continue;
    let slot = 0;
    while (taken.has(slot)) slot += 1;
    slots[symbol] = slot;
    taken.add(slot);
  }
  return slots;
}

export interface ChartPoint {
  time: string;
  value: number;
}

/** Points for lightweight-charts: finite values, one per day, in increasing time order. */
export function chartPoints(
  points: { trade_date: string; value: number | null | undefined }[],
): ChartPoint[] {
  const byDay = new Map<string, number>();
  for (const point of points) {
    if (point.value === null || point.value === undefined || !Number.isFinite(point.value))
      continue;
    byDay.set(point.trade_date, point.value);
  }
  return [...byDay.entries()]
    .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0))
    .map(([time, value]) => ({ time, value }));
}

export type Extreme = "high" | "low" | null;

/** Which cells hold the highest and the lowest of a row; nothing when fewer than two values. */
export function extremes(values: (number | null | undefined)[]): Extreme[] {
  const known = values.filter((value): value is number => typeof value === "number");
  if (known.length < 2) return values.map(() => null);
  const high = Math.max(...known);
  const low = Math.min(...known);
  if (high === low) return values.map(() => null);
  return values.map((value) => (value === high ? "high" : value === low ? "low" : null));
}

/** The cells holding the best value of a fundamentals row, if the metric has a direction. */
export function bestCells(
  values: (number | null | undefined)[],
  better: FundamentalMetric["better"],
): boolean[] {
  const marks = extremes(values);
  // A negative P/E or PEG means losses, never the cheapest.
  const losses = values.map(
    (value) => better === "lower" && typeof value === "number" && value < 0,
  );
  if (better === "lower" && losses.some(Boolean)) {
    const positive = values.map((value, index) => (losses[index] ? null : value));
    return extremes(positive).map((mark) => mark === "low");
  }
  if (better === "higher") return marks.map((mark) => mark === "high");
  if (better === "lower") return marks.map((mark) => mark === "low");
  return values.map(() => false);
}

export function formatFundamental(
  value: number | null | undefined,
  unit: FundamentalMetric["unit"],
): string {
  if (value === null || value === undefined) return "-";
  if (unit === "fraction") return formatPct(value);
  if (unit === "percent") return `${value.toFixed(2)}%`;
  if (unit === "money") return formatCompact(value);
  return value.toFixed(2);
}

export function fundamentalValue(
  snapshot: FundamentalSnapshot | undefined,
  key: string,
): number | null {
  return snapshot?.values.find((item) => item.key === key)?.value ?? null;
}

/** Catalog entries worth a row in the side-by-side table: anything but price-unit overlays. */
export function tableRows(catalog: IndicatorInfo[], bars: IndicatorBar[]): IndicatorInfo[] {
  return catalog.filter(
    (info) =>
      info.kind !== "overlay" &&
      bars.some((bar) => {
        const value = valueOf(bar, info.column);
        return value !== null && value !== undefined && value !== "";
      }),
  );
}

export function numericCell(bar: IndicatorBar | undefined, column: string): number | null {
  if (!bar) return null;
  const value = valueOf(bar, column);
  return typeof value === "number" ? value : null;
}

export function displayCell(bar: IndicatorBar | undefined, info: IndicatorInfo): string {
  return bar ? formatValue(valueOf(bar, info.column), info) : "-";
}

/** Tick labels for an indicator: percentages for fractions, plain numbers otherwise. */
export function formatIndicator(value: number, percent: boolean): string {
  return formatValue(value, { percent });
}

interface MatrixCell {
  first: string;
  second: string;
  correlation: number | null;
  observations: number;
  label: string;
}

/** Both halves of the correlation matrix and its diagonal, in the selection's order. */
export function correlationMatrix(cells: CorrelationCell[], symbols: string[]): MatrixCell[] {
  const lookup = new Map<string, CorrelationCell>();
  for (const cell of cells) {
    lookup.set(`${cell.first}|${cell.second}`, cell);
    lookup.set(`${cell.second}|${cell.first}`, cell);
  }
  const matrix: MatrixCell[] = [];
  for (const first of symbols) {
    for (const second of symbols) {
      const cell = first === second ? null : lookup.get(`${first}|${second}`);
      const correlation = first === second ? 1 : (cell?.correlation ?? null);
      matrix.push({
        first,
        second,
        correlation,
        observations: cell?.observations ?? 0,
        label: correlation === null ? "-" : correlation.toFixed(2).replace(/^-(0\.0+)$/, "$1"),
      });
    }
  }
  return matrix;
}

/** A heatmap of return correlations, shaded on one hue from 0 to 1 and labelled in each cell. */
export function correlationSpec(
  cells: CorrelationCell[],
  symbols: string[],
  theme?: ThemeName,
): TopLevelSpec {
  const order = { sort: symbols };
  const palette = chartPalette(theme);
  return {
    $schema: "https://vega.github.io/schema/vega-lite/v6.json",
    data: { values: correlationMatrix(cells, symbols) },
    encoding: {
      x: {
        field: "second",
        type: "nominal",
        title: null,
        ...order,
        axis: { orient: "top", labelAngle: 0 },
      },
      y: { field: "first", type: "nominal", title: null, ...order },
    },
    layer: [
      {
        mark: { type: "rect", cornerRadius: 2 },
        encoding: {
          color: {
            field: "correlation",
            type: "quantitative",
            title: "Correlation",
            scale: { domain: [0, 1], clamp: true, range: [...palette.ramp] },
          },
          tooltip: [
            { field: "first", type: "nominal", title: "Ticker" },
            { field: "second", type: "nominal", title: "With" },
            { field: "correlation", type: "quantitative", title: "Correlation", format: ".2f" },
            { field: "observations", type: "quantitative", title: "Shared returns" },
          ],
        },
      },
      {
        mark: { type: "text", fontSize: 12 },
        encoding: {
          text: { field: "label", type: "nominal" },
          color: {
            condition: { test: "datum.correlation > 0.6", value: palette.surface },
            value: palette.textStrong,
          },
        },
      },
    ],
  };
}

export interface Reading {
  key: string;
  label: string;
  value: string;
  definition: string;
  interpretation?: string;
}
