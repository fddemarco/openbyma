import { expect, it } from "vitest";
import type { RiskMeasureInfo, StrategyResult } from "@/user/api/client";
import {
  DEFAULT_FORM,
  METRICS,
  bestStrategy,
  formFromQuery,
  heldTickers,
  partialWindow,
  queryFromForm,
  requestFromForm,
  riskBand,
  riskPosition,
  riskProfileOf,
  strategyStyle,
} from "@/user/lib/portfolio";

const VOLATILITY: RiskMeasureInfo = {
  measure: "volatility",
  label: "Volatility / yr",
  method: "Mean-variance",
  definition: "Std",
  interpretation: "Bumpy",
  references: [],
  presets: [
    { profile: "conservative", label: "Conservative", limit: 0.35 },
    { profile: "moderate", label: "Moderate", limit: 0.45 },
    { profile: "aggressive", label: "Aggressive", limit: 0.6 },
  ],
};

function result(strategy: StrategyResult["strategy"], sharpe: number | null): StrategyResult {
  return {
    strategy,
    label: strategy,
    weights: [
      { symbol: "GGAL", weight: strategy === "hrp" ? 0.7 : 0.4 },
      { symbol: "YPFD", weight: 0.3 },
    ],
    metrics:
      sharpe === null
        ? null
        : {
            annualized_return: 0.1,
            annualized_volatility: 0.2,
            sharpe,
            sortino: 1,
            max_drawdown: sharpe / 10,
            cvar_95: 0.03,
            cdar_95: 0.05,
            calmar: 1,
            total_return: 0.05,
          },
    equity: [],
    partial_equity: [],
    risk: null,
    error: null,
  };
}

it("round-trips the form through the URL, keeping only changed fields", () => {
  expect(queryFromForm(DEFAULT_FORM)).toEqual({});
  const form = {
    ...DEFAULT_FORM,
    minAvgTurnover: 1e8,
    panels: ["cedears"],
    strategies: ["hrp" as const],
  };
  const query = queryFromForm(form);
  expect(query).toEqual({ min_turnover: "100000000", panels: "cedears", strategies: "hrp" });
  expect(formFromQuery(query)).toEqual(form);
});

it("ignores unknown strategies and bad numbers in the URL", () => {
  const form = formFromQuery({ strategies: "hrp,nope", train: "abc" });
  expect(form.strategies).toEqual(["hrp"]);
  expect(form.trainBars).toBe(DEFAULT_FORM.trainBars);
});

it("builds the API request", () => {
  const request = requestFromForm(DEFAULT_FORM);
  expect(request.universe?.min_traded_share).toBe(0.95);
  expect(request.train_bars).toBe(120);
});

it("gives every strategy a distinct style without cycling colors alone", () => {
  expect(strategyStyle("equal_weight")).toEqual({ color: "#2a78d6", dashed: false });
  expect(strategyStyle("herc")).toEqual({ color: "#2a78d6", dashed: true });
  expect(strategyStyle("max_return_capped").dashed).toBe(true);
  expect(strategyStyle("max_return_capped").color).toBe(strategyStyle("inverse_volatility").color);
});

it("round-trips the risk cap through the URL and the request", () => {
  const form = { ...DEFAULT_FORM, riskMeasure: "cdar" as const, riskLimit: 0.2 };
  const query = queryFromForm(form);
  expect(query).toEqual({ risk: "cdar", risk_limit: "0.2" });
  expect(formFromQuery(query)).toEqual(form);
  expect(requestFromForm(form).risk_cap).toEqual({ measure: "cdar", limit: 0.2 });
  expect(requestFromForm(DEFAULT_FORM).risk_cap).toBeNull();
  expect(formFromQuery({ risk: "nope", risk_limit: "-1" })).toEqual(DEFAULT_FORM);
});

it("places risk values in profile bands", () => {
  expect(riskBand(0.2, VOLATILITY)).toBe("conservative");
  expect(riskBand(0.35, VOLATILITY)).toBe("conservative");
  expect(riskBand(0.4, VOLATILITY)).toBe("moderate");
  expect(riskBand(0.6, VOLATILITY)).toBe("aggressive");
  expect(riskBand(0.61, VOLATILITY)).toBe("above");
});

it("puts the presets at quarter marks of the scale", () => {
  expect(riskPosition(0, VOLATILITY)).toBe(0);
  expect(riskPosition(0.35, VOLATILITY)).toBeCloseTo(0.25);
  expect(riskPosition(0.4, VOLATILITY)).toBeCloseTo(0.375);
  expect(riskPosition(0.6, VOLATILITY)).toBeCloseTo(0.75);
  expect(riskPosition(1.2, VOLATILITY)).toBeCloseTo(1);
  expect(riskPosition(5, VOLATILITY)).toBe(1);
});

it("names the profile a limit matches", () => {
  expect(riskProfileOf(null, VOLATILITY)).toBe("none");
  expect(riskProfileOf(0.45, VOLATILITY)).toBe("moderate");
  expect(riskProfileOf(0.5, VOLATILITY)).toBe("custom");
});

it("finds the best strategy per metric direction", () => {
  const results = [result("hrp", 1.5), result("herc", 0.5), result("min_cvar", null)];
  const sharpe = METRICS.find((metric) => metric.key === "sharpe")!;
  const drawdown = METRICS.find((metric) => metric.key === "max_drawdown")!;
  expect(bestStrategy(results, sharpe)).toBe("hrp");
  expect(bestStrategy(results, drawdown)).toBe("herc");
});

it("orders held tickers by their largest weight", () => {
  expect(heldTickers([result("herc", 1), result("hrp", 1)])).toEqual(["GGAL", "YPFD"]);
});

it("finds the partial window from any strategy that has one", () => {
  expect(partialWindow([result("hrp", 1)])).toBeNull();
  const held = {
    ...result("equal_weight", 1),
    partial_equity: [
      { trade_date: "2026-10-21", value: 1.01 },
      { trade_date: "2026-10-22", value: 1.02 },
      { trade_date: "2026-10-23", value: 1.0 },
    ],
  };
  expect(partialWindow([result("hrp", 1), held])).toEqual({
    start: "2026-10-21",
    end: "2026-10-23",
    days: 3,
  });
});
