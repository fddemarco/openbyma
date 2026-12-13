import { describe, expect, it } from "vitest";
import type { CompareSeries, Spread } from "@/user/api/client";
import { filterSpreads, seriesFor } from "@/user/lib/spreads";

function spread(symbol: string, gap: number, turnover: number, mep: number | null): Spread {
  return {
    byma_symbol: symbol,
    us_symbol: symbol,
    name: `${symbol} corp`,
    ratio: 10,
    ratio_estimated: false,
    ars_close: 1000,
    ars_turnover: turnover,
    us_close: 10,
    implied_ccl: 1000,
    gap_to_median: gap,
    mep_close: null,
    mep_gap: mep,
  };
}

const rows = [
  spread("KO", -0.02, 5e6, 0.01),
  spread("AAPL", 0.01, 9e8, null),
  spread("MSFT", 0.03, 2e7, 0.05),
];

describe("filterSpreads", () => {
  it("filters by text and turnover and sorts", () => {
    const base = { text: "", minTurnover: 1e7, sort: "gap" as const };
    expect(filterSpreads(rows, base).map((r) => r.byma_symbol)).toEqual(["AAPL", "MSFT"]);
    expect(filterSpreads(rows, { ...base, minTurnover: 0, sort: "turnover" })[0]!.byma_symbol).toBe(
      "AAPL",
    );
    expect(
      filterSpreads(rows, { ...base, minTurnover: 0, sort: "mep" }).map((r) => r.byma_symbol),
    ).toEqual(["KO", "MSFT", "AAPL"]);
    expect(filterSpreads(rows, { ...base, minTurnover: 0, text: "ms co" })).toEqual([]);
    expect(filterSpreads(rows, { ...base, minTurnover: 0, text: "corp" })).toHaveLength(3);
  });
});

describe("seriesFor", () => {
  const series: CompareSeries[] = [
    {
      key: "byma_ars",
      label: "a",
      currency: "ARS",
      points: [{ trade_date: "2026-12-04", value: 1 }],
    },
    { key: "nyse", label: "n", currency: "USD", points: [{ trade_date: "2026-12-04", value: 2 }] },
    { key: "byma_usd", label: "u", currency: "USD", points: [] },
  ];
  it("picks the mode's series and skips empty ones", () => {
    expect(seriesFor("both", series).map((s) => s.key)).toEqual(["nyse"]);
    expect(seriesFor("byma", series).map((s) => s.key)).toEqual(["byma_ars"]);
    expect(seriesFor("ccl", series)).toEqual([]);
  });
});
