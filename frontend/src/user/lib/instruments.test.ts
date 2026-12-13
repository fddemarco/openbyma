import { expect, it } from "vitest";
import type { InstrumentLine } from "@/user/api/client";
import {
  filterLines,
  formatMoney,
  resultSeries,
  signalSplit,
  summaryLink,
} from "@/user/lib/instruments";

function line(partial: Partial<InstrumentLine>): InstrumentLine {
  return {
    symbol: "GGAL",
    market: "byma",
    status: "held",
    name: null,
    ...partial,
  } as InstrumentLine;
}

it("filters by status and text", () => {
  const lines = [
    line({ symbol: "GGAL" }),
    line({ symbol: "AAPL", status: "closed", name: "Apple Inc." }),
    line({ symbol: "SPY", status: "watching" }),
  ];
  expect(filterLines(lines, "all", "").map((item) => item.symbol)).toEqual(["GGAL", "AAPL", "SPY"]);
  expect(filterLines(lines, "closed", "").map((item) => item.symbol)).toEqual(["AAPL"]);
  expect(filterLines(lines, "all", "apple").map((item) => item.symbol)).toEqual(["AAPL"]);
});

it("formats money in its currency", () => {
  expect(formatMoney(1234567.4, "ARS")).toBe("ARS 1,234,567");
  expect(formatMoney(-50, "USD")).toBe("-US$ 50");
  expect(formatMoney(null, "USD")).toBe("-");
});

it("splits the signal counts only when all three are known", () => {
  expect(signalSplit({ signals_positive: 3, signals_neutral: 1, signals_negative: 2 })).toEqual({
    positive: 3,
    neutral: 1,
    negative: 2,
    total: 6,
  });
  expect(
    signalSplit({ signals_positive: null, signals_neutral: 1, signals_negative: 2 }),
  ).toBeNull();
});

it("links each instrument to its Summary tab", () => {
  expect(summaryLink({ symbol: "GGAL", market: "byma" })).toBe("/indicators/GGAL?tab=summary");
  expect(summaryLink({ symbol: "BRK-B", market: "us" })).toBe(
    "/indicators/BRK-B?tab=summary&market=us",
  );
});

it("orders result points by day without duplicates", () => {
  const points = [
    { trade_date: "2026-03-03", result: 2, realized: 0 },
    { trade_date: "2026-03-02", result: 1, realized: 0 },
    { trade_date: "2026-03-03", result: 3, realized: 1 },
  ];
  expect(resultSeries(points, "result")).toEqual([
    { time: "2026-03-02", value: 1 },
    { time: "2026-03-03", value: 3 },
  ]);
  expect(resultSeries(points, "realized").at(-1)).toEqual({ time: "2026-03-03", value: 1 });
});
