import { describe, expect, it } from "vitest";
import type { StrategyBacktest } from "@/user/api/client";
import { CHART_PALETTES } from "@/lib/theme";
import { backtest, gridResult } from "@/user/test/portfolioData";
import {
  blankStrategy,
  confidenceText,
  formatComponents,
  formatParameter,
  gridSpec,
  monthlyTable,
  parseComponents,
  rank,
  returnTone,
  sweepable,
  duplicate,
  formatAssets,
  formatMetric,
  formatPercent,
  parseAssets,
  slugify,
  strategyColor,
} from "@/user/lib/strategies";

describe("strategies helpers", () => {
  it("parses and formats tickers with weights in percent", () => {
    const assets = parseAssets("spy 60, TLT 30,CASH 10, bad, NOPE x");
    expect(assets).toEqual([
      { symbol: "SPY", weight: 0.6 },
      { symbol: "TLT", weight: 0.3 },
      { symbol: "CASH", weight: 0.1 },
    ]);
    expect(formatAssets(assets)).toBe("SPY 60, TLT 30, CASH 10");
  });

  it("formats metrics", () => {
    expect(formatPercent(0.1234)).toBe("+12.3%");
    expect(formatPercent(-0.05)).toBe("-5.0%");
    expect(formatPercent(null)).toBe("-");
    expect(formatMetric(3, false)).toBe("3");
    expect(formatMetric(1.234, false)).toBe("1.23");
    expect(formatMetric(0.1, true)).toBe("10.0%");
    expect(formatMetric(0.1, true, true)).toBe("+10.0%");
  });

  it("keeps a color per strategy key, whatever is shown", () => {
    const keys = ["a", "b", "c"];
    expect(strategyColor("b", keys)).toEqual(strategyColor("b", ["a", "b"]));
    expect(strategyColor("a", keys).color).not.toBe(strategyColor("b", keys).color);
  });

  it("duplicates a predefined strategy as an editable one", () => {
    const copy = duplicate({
      ...blankStrategy(),
      key: "buy-and-hold",
      name: "Buy and hold",
      builtin: true,
    });
    expect(copy.builtin).toBe(false);
    expect(copy.key).toBe("buy-and-hold-my-version");
    expect(slugify("  Sixty / Forty!  ")).toBe("sixty-forty");
  });

  it("lists the rules a sweep can vary", () => {
    expect(sweepable(blankStrategy())).toEqual([]);
    expect(
      sweepable({
        ...blankStrategy(),
        trend_window: 200,
        rebalance: "band",
        momentum_top: 1,
        weighting: "hrp",
      }),
    ).toEqual(["trend_window", "band", "momentum_top", "momentum_window", "risk_window"]);
    expect(formatParameter("band", 0.05)).toBe("5%");
    expect(formatParameter("trend_window", 200)).toBe("200");
  });

  it("parses blend components", () => {
    const parts = parseComponents("Calendar-Rebalance 50, trend-filter-200 50");
    expect(parts).toEqual([
      { key: "calendar-rebalance", weight: 0.5 },
      { key: "trend-filter-200", weight: 0.5 },
    ]);
    expect(formatComponents(parts)).toBe("calendar-rebalance 50, trend-filter-200 50");
  });

  it("builds the monthly table, newest year first, with compounded totals", () => {
    const rows = monthlyTable([
      { year: 2025, month: 12, value: 0.1 },
      { year: 2026, month: 1, value: 0.1 },
      { year: 2026, month: 2, value: -0.1 },
    ]);
    expect(rows.map((row) => row.year)).toEqual([2026, 2025]);
    expect(rows[0]!.total).toBeCloseTo(1.1 * 0.9 - 1);
    expect(rows[1]!.months[11]).toBe(0.1);
    expect(rows[1]!.months[0]).toBeNull();
    expect(returnTone(null)).toBe("transparent");
    expect(returnTone(0.2)).toBe("color-mix(in srgb, var(--obm-gain-mark) 50%, transparent)");
    expect(returnTone(-0.01)).toContain("--obm-loss-mark");
  });

  it("words the deflated Sharpe ratio", () => {
    expect(confidenceText(null).text).toBe("-");
    const strong = confidenceText({
      trials: 3,
      probabilistic_sharpe: 0.99,
      deflated_sharpe: 0.97,
      luck_sharpe: 0.5,
    });
    expect(strong).toEqual({ text: "97%", tone: "text-ok" });
  });

  it("ranks results with no-result rows last", () => {
    const none = backtest("none", "None", false);
    const low = backtest("low", "Low");
    const high: StrategyBacktest = backtest("high", "High");
    high.metrics!.max_drawdown = -0.3;
    expect(rank([none, high, low], "max_drawdown").map((row) => row.key)).toEqual([
      "low",
      "high",
      "none",
    ]);
  });
});

describe("gridSpec", () => {
  it("draws one cell per pair, outlines the chosen one and centres the colors on zero", () => {
    const palette = CHART_PALETTES.light;
    const spec = gridSpec(gridResult(), palette) as unknown as {
      data: { values: { row: string; column: string; label: string; chosen: boolean }[] };
      layer: { mark: { type: string; stroke?: string }; encoding?: Record<string, unknown> }[];
    };
    const values = spec.data.values;
    expect(values).toHaveLength(25);
    expect(values.filter((cell) => cell.chosen)).toEqual([
      expect.objectContaining({ row: "200", column: "50%", label: "0.00" }),
    ]);
    expect(values.find((cell) => cell.row === "150")?.label).toBe("-");
    const [cells, outline] = spec.layer;
    expect(cells?.encoding?.color).toMatchObject({
      field: "sharpe",
      scale: { domain: [-0.5, 0, 0.5], range: [palette.down, palette.surface, palette.up] },
    });
    expect(outline?.mark.stroke).toBe(palette.textStrong);
  });
});
