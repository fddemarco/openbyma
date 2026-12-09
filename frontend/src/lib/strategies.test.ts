import { describe, expect, it } from "vitest";
import {
  blankStrategy,
  duplicate,
  formatAssets,
  formatMetric,
  formatPercent,
  parseAssets,
  slugify,
  strategyColor,
} from "@/lib/strategies";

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
});
