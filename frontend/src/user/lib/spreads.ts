/** Pure helpers for CEDEAR spreads and the BYMA / NYSE comparison (no Vue, unit-tested). */
import type { CompareSeries, Spread } from "@/user/api/client";

export type CompareMode = "byma" | "nyse" | "both" | "ccl";

export const COMPARE_MODES: Record<CompareMode, { label: string; keys: string[] }> = {
  byma: { label: "BYMA", keys: ["byma_ars"] },
  nyse: { label: "NYSE", keys: ["nyse"] },
  both: { label: "Both (USD)", keys: ["nyse", "byma_usd"] },
  ccl: { label: "Implied CCL", keys: ["implied_ccl"] },
};

/** One color per series key, fixed whatever the mode shows. */
export const SERIES_COLOR: Record<string, string> = {
  byma_ars: "#2a78d6",
  byma_usd: "#2a78d6",
  nyse: "#eb6834",
  implied_ccl: "#6250d6",
};

/** The series a mode draws, in a fixed order; modes whose series are missing are empty. */
export function seriesFor(mode: CompareMode, series: CompareSeries[]): CompareSeries[] {
  return COMPARE_MODES[mode].keys.flatMap((key) =>
    series.filter((s) => s.key === key && s.points.length),
  );
}

export type SpreadSort = "gap" | "turnover" | "mep" | "symbol";

export interface SpreadFilter {
  text: string;
  minTurnover: number;
  sort: SpreadSort;
}

/** Rows matching the text (CEDEAR, US ticker or name) and turnover, in the chosen order. */
export function filterSpreads(rows: Spread[], filter: SpreadFilter): Spread[] {
  const text = filter.text.trim().toUpperCase();
  const kept = rows.filter(
    (row) =>
      row.ars_turnover >= filter.minTurnover &&
      (!text ||
        row.byma_symbol.includes(text) ||
        row.us_symbol.includes(text) ||
        (row.name ?? "").toUpperCase().includes(text)),
  );
  const key: Record<SpreadSort, (row: Spread) => number | string> = {
    gap: (row) => row.gap_to_median,
    turnover: (row) => -row.ars_turnover,
    mep: (row) => row.mep_gap ?? Number.POSITIVE_INFINITY,
    symbol: (row) => row.byma_symbol,
  };
  return [...kept].sort((a, b) => {
    const left = key[filter.sort](a);
    const right = key[filter.sort](b);
    return left < right ? -1 : left > right ? 1 : 0;
  });
}
