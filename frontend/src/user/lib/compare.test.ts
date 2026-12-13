import { describe, expect, it } from "vitest";
import {
  bestCells,
  chartPoints,
  colorSlots,
  correlationMatrix,
  correlationSpec,
  extremes,
  formatFundamental,
  parseCount,
  parseCurrency,
  parseSymbols,
  serializeSymbols,
  tableRows,
} from "@/user/lib/compare";
import { CATALOG, bar } from "@/user/test/indicatorData";

describe("symbols in the URL", () => {
  it("upper-cases, drops blanks and repeats, and keeps six", () => {
    expect(parseSymbols("ggal, bma,,GGAL ,a,b,c,d,e")).toEqual(["GGAL", "BMA", "A", "B", "C", "D"]);
    expect(parseSymbols(undefined)).toEqual([]);
    expect(serializeSymbols(["GGAL", "BMA"])).toBe("GGAL,BMA");
    expect(serializeSymbols([])).toBeUndefined();
  });

  it("parses counts and currencies with fallbacks", () => {
    expect(parseCount("180", 365, [90, 180])).toBe(180);
    expect(parseCount("181", 365, [90, 180])).toBe(365);
    expect(parseCount("-3", 60)).toBe(60);
    expect(parseCurrency("USD")).toBe("USD");
    expect(parseCurrency("EUR")).toBe("ARS");
  });
});

describe("colorSlots", () => {
  it("keeps a ticker's color when others come and go", () => {
    const first = colorSlots(["GGAL", "BMA", "YPFD"]);
    expect(first).toEqual({ GGAL: 0, BMA: 1, YPFD: 2 });
    const removed = colorSlots(["GGAL", "YPFD"], first);
    expect(removed).toEqual({ GGAL: 0, YPFD: 2 });
    // A new ticker takes the lowest free slot.
    expect(colorSlots(["GGAL", "YPFD", "PAMP"], removed)).toEqual({ GGAL: 0, YPFD: 2, PAMP: 1 });
  });
});

describe("chartPoints", () => {
  it("sorts by day, keeps one point per day and drops empty values", () => {
    expect(
      chartPoints([
        { trade_date: "2026-01-03", value: 3 },
        { trade_date: "2026-01-01", value: 1 },
        { trade_date: "2026-01-02", value: null },
        { trade_date: "2026-01-01", value: 2 },
        { trade_date: "2026-01-04", value: Number.NaN },
      ]),
    ).toEqual([
      { time: "2026-01-01", value: 2 },
      { time: "2026-01-03", value: 3 },
    ]);
  });
});

describe("row marks", () => {
  it("marks the highest and lowest of a row", () => {
    expect(extremes([3, null, 1, 2])).toEqual(["high", null, "low", null]);
    expect(extremes([3, null])).toEqual([null, null]);
    expect(extremes([2, 2])).toEqual([null, null]);
  });

  it("marks the best fundamental by its direction and never a loss", () => {
    expect(bestCells([12, 8, 20], "lower")).toEqual([false, true, false]);
    expect(bestCells([12, -4, 20], "lower")).toEqual([true, false, false]);
    expect(bestCells([0.1, 0.3, null], "higher")).toEqual([false, true, false]);
    expect(bestCells([1, 2], null)).toEqual([false, false]);
  });

  it("formats fundamentals by unit", () => {
    expect(formatFundamental(0.123, "fraction")).toBe("+12.3%");
    expect(formatFundamental(2.5, "percent")).toBe("2.50%");
    expect(formatFundamental(1_500_000_000, "money")).toBe("1.5B");
    expect(formatFundamental(14.234, "ratio")).toBe("14.23");
    expect(formatFundamental(null, "ratio")).toBe("-");
  });
});

describe("tableRows", () => {
  it("leaves out price overlays and indicators nobody has", () => {
    const rows = tableRows(CATALOG, [bar("GGAL", { sma_50: 100, rsi_14: 55 })]);
    expect(rows.map((info) => info.column)).toEqual(["rsi_14"]);
  });
});

describe("correlations", () => {
  const cells = [
    { first: "GGAL", second: "BMA", correlation: 0.8, observations: 99 },
    { first: "GGAL", second: "YPFD", correlation: null, observations: 2 },
  ];

  it("fills both halves and the diagonal", () => {
    const matrix = correlationMatrix(cells, ["GGAL", "BMA", "YPFD"]);
    expect(matrix).toHaveLength(9);
    const at = (first: string, second: string) =>
      matrix.find((cell) => cell.first === first && cell.second === second);
    expect(at("BMA", "GGAL")?.correlation).toBe(0.8);
    expect(at("GGAL", "GGAL")?.label).toBe("1.00");
    expect(at("YPFD", "GGAL")?.label).toBe("-");
    expect(at("BMA", "YPFD")?.correlation).toBeNull();
  });

  it("builds a labelled heatmap in the selection's order", () => {
    const spec = correlationSpec(cells, ["GGAL", "BMA"]) as unknown as {
      encoding: { x: { sort: string[] } };
      layer: { mark: { type: string } }[];
    };
    expect(spec.encoding.x.sort).toEqual(["GGAL", "BMA"]);
    expect(spec.layer.map((layer) => layer.mark.type)).toEqual(["rect", "text"]);
  });
});
