/** Fixtures for the Holdings and Strategies view tests. */
import type {
  PortfolioReview,
  StrategyBacktest,
  StrategyComparison,
  StrategyDetail,
} from "@/lib/api/client";
import { blankStrategy } from "@/lib/strategies";

export function detail(key: string, name: string, builtin = true): StrategyDetail {
  return {
    strategy: {
      ...blankStrategy(),
      key,
      name,
      builtin,
      summary: `${name} in one line`,
      evidence: "Some evidence",
      references: ["A paper (2020)"],
    },
    steps: ["Start from your holdings.", "Never rebalance."],
  };
}

export function backtest(key: string, name: string, ok = true): StrategyBacktest {
  return ok
    ? {
        key,
        name,
        status: "ok",
        reason: null,
        start: "2025-12-08",
        end: "2026-12-07",
        weights: [{ symbol: "SPY", weight: 1 }],
        excluded: [],
        metrics: {
          total_return: 0.12,
          annual_return: 0.12,
          volatility: 0.15,
          max_drawdown: -0.1,
          sharpe: 0.8,
          rebalances: 2,
          turnover: 0.3,
          costs: 0.001,
        },
        equity: [
          { trade_date: "2025-12-08", value: 1 },
          { trade_date: "2026-12-07", value: 1.12 },
        ],
      }
    : {
        key,
        name,
        status: "no_result",
        reason: "No holdings with a dollar price history.",
        start: null,
        end: null,
        weights: [],
        excluded: [],
        metrics: null,
        equity: [],
      };
}

export function comparison(): StrategyComparison {
  return {
    years: 5,
    benchmark: backtest("benchmark", "SPY (benchmark)"),
    results: [backtest("buy-and-hold", "Buy and hold"), backtest("trend", "Trend", false)],
  };
}

export function review(): PortfolioReview {
  return {
    as_of: "2026-12-08",
    notes: [],
    allocation: {
      total_usd: 10000,
      ccl: 1500,
      sleeves: [
        {
          key: "cedears",
          label: "CEDEARs",
          value_usd: 8000,
          weight: 0.8,
          target: 0.5,
          drift: 0.3,
          outside_band: true,
          trade_usd: null,
        },
        {
          key: "cash",
          label: "Cash",
          value_usd: 2000,
          weight: 0.2,
          target: 0.5,
          drift: -0.3,
          outside_band: true,
          trade_usd: null,
        },
      ],
      unassigned_usd: 0,
      usd_share: 1,
      usd_target: null,
      breaches: [{ scope: "position", name: "AAPL", weight: 0.8, cap: 0.05 }],
      review_due: false,
      next_review: "2027-06-01",
      underweight: "Cash",
      usd_return: 0.2,
      benchmark_return: 0.1,
      benchmark: "SPY",
    },
    positions: [],
    discipline: {
      month_trades: 0,
      max_trades: 4,
      month_cost_usd: 0,
      cost_budget_usd: 20,
      realized_gains_usd: 0,
      realized_losses_usd: 0,
      realized_winners: 0,
      realized_losers: 0,
      winner_median_days: null,
      losers_held_long: [],
      routes: [],
    },
  };
}
