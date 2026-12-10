import { expect, it } from "vitest";
import type { StrategyResult } from "@/user/api/client";
import {
  DEFAULT_FORM,
  METRICS,
  bestStrategy,
  formFromQuery,
  heldTickers,
  partialWindow,
  queryFromForm,
  requestFromForm,
  strategyStyle,
} from "@/user/lib/portfolio";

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
            calmar: 1,
            total_return: 0.05,
          },
    equity: [],
    partial_equity: [],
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

it("gives nine strategies distinct styles without cycling colors alone", () => {
  expect(strategyStyle("equal_weight")).toEqual({ color: "#2a78d6", dashed: false });
  expect(strategyStyle("herc")).toEqual({ color: "#2a78d6", dashed: true });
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
