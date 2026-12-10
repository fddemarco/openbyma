import { describe, expect, it } from "vitest";
import type { IndicatorBar, IndicatorInfo } from "@/user/api/client";
import {
  ICHIMOKU_SHIFT,
  compareCells,
  formatValue,
  groupByFamily,
  parseList,
  patternMarkers,
  seriesPoints,
  studies,
  weekdaysAfter,
} from "@/user/lib/indicators";

function info(overrides: Partial<IndicatorInfo>): IndicatorInfo {
  return {
    column: "x",
    label: "X",
    family: "trend",
    kind: "overlay",
    pane: "price",
    params: "",
    definition: "",
    interpretation: "",
    group: null,
    reference_lines: [],
    percent: false,
    ...overrides,
  };
}

function bar(trade_date: string, values: Partial<IndicatorBar>): IndicatorBar {
  return { trade_date, symbol: "GGAL", settlement: "24HS", ...values } as IndicatorBar;
}

describe("studies", () => {
  it("groups columns and skips readings-only ones", () => {
    const result = studies([
      info({ column: "macd", group: "macd", pane: "separate" }),
      info({ column: "macd_signal", group: "macd", pane: "separate" }),
      info({ column: "sma_50", label: "SMA 50" }),
      info({ column: "dist_sma_200", pane: "none" }),
    ]);
    expect(result.map((study) => [study.id, study.label, study.columns.length])).toEqual([
      ["macd", "MACD", 2],
      ["sma_50", "SMA 50", 1],
    ]);
  });
});

it("groups the catalog by family in order", () => {
  const groups = groupByFamily([
    info({ column: "a" }),
    info({ column: "b", family: "risk" }),
    info({ column: "c" }),
  ]);
  expect(groups.map(([family, list]) => [family, list.length])).toEqual([
    ["trend", 2],
    ["risk", 1],
  ]);
});

it("formats values by kind", () => {
  expect(formatValue(null)).toBe("—");
  expect(formatValue("uptrend")).toBe("uptrend");
  expect(formatValue(0.3123, { percent: true })).toBe("31.2%");
  expect(formatValue(1234567)).toBe("1.2M");
  expect(formatValue(152.345)).toBe("152.3");
  expect(formatValue(1.2345)).toBe("1.23");
  expect(formatValue(0.12345)).toBe("0.123");
});

it("lists weekdays after a date", () => {
  expect(weekdaysAfter("2026-10-23", 3)).toEqual(["2026-10-26", "2026-10-27", "2026-10-28"]);
});

describe("seriesPoints", () => {
  const bars = [bar("2026-10-21", { sma_20: null }), bar("2026-10-22", { sma_20: 10 })];

  it("drops nulls", () => {
    expect(seriesPoints(bars, "sma_20")).toEqual([{ time: "2026-10-22", value: 10 }]);
  });

  it("shifts the Ichimoku spans ahead", () => {
    const spans = [bar("2026-10-22", { senkou_a: 5 })];
    const [point] = seriesPoints(spans, "senkou_a");
    expect(point?.value).toBe(5);
    expect(point?.time).toBe(weekdaysAfter("2026-10-22", ICHIMOKU_SHIFT).at(-1));
  });
});

it("marks bars with a net pattern score", () => {
  const markers = patternMarkers([
    bar("2026-10-21", { cdl_bullish: "Hammer", cdl_score: 1 }),
    bar("2026-10-22", { cdl_bullish: "Doji", cdl_bearish: "Spinning Top", cdl_score: 0 }),
    bar("2026-10-23", { cdl_bearish: "Evening Star", cdl_score: -1 }),
  ]);
  expect(markers).toEqual([
    { time: "2026-10-21", bullish: true, text: "Hammer" },
    { time: "2026-10-23", bullish: false, text: "Evening Star" },
  ]);
});

it("parses list query values", () => {
  expect(parseList("rsi_14,macd", [])).toEqual(["rsi_14", "macd"]);
  expect(parseList("", ["x"])).toEqual([]);
  expect(parseList(undefined, ["x"])).toEqual(["x"]);
});

it("sorts nulls last in both directions", () => {
  const values = [2, null, 5, 1];
  expect([...values].sort((a, b) => compareCells(a, b, false))).toEqual([1, 2, 5, null]);
  expect([...values].sort((a, b) => compareCells(a, b, true))).toEqual([5, 2, 1, null]);
});
