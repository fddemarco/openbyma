/** Fixtures for the Holdings and Strategies view tests. */
import type {
  Incubation,
  PortfolioReview,
  GridResult,
  StartResult,
  SweepResult,
  StrategyBacktest,
  StrategyComparison,
  StrategyDetail,
} from "@/user/api/client";
import { blankStrategy } from "@/user/lib/strategies";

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
          worst_12_months: -0.05,
          worst_year: null,
          longest_drawdown_days: 40,
          sharpe: 0.8,
          sortino: 1.1,
          calmar: 1.2,
          rebalances: 2,
          turnover: 0.3,
          costs: 0.001,
        },
        relative: {
          benchmark: "SPY",
          benchmark_annual_return: 0.1,
          excess_annual_return: 0.02,
          beta: 0.9,
          correlation: 0.95,
          tracking_error: 0.04,
          up_capture: 0.95,
          down_capture: 0.8,
        },
        confidence: {
          trials: 12,
          probabilistic_sharpe: 0.85,
          deflated_sharpe: 0.42,
          luck_sharpe: 1.6,
        },
        uncertainty: null,
        equity: [
          { trade_date: "2025-12-08", value: 1 },
          { trade_date: "2026-12-07", value: 1.12 },
        ],
        drawdown: [],
        monthly: [],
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
        relative: null,
        confidence: null,
        uncertainty: null,
        equity: [],
        drawdown: [],
        monthly: [],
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

export function incubation(key: string, status: Incubation["status"] = "failed"): Incubation {
  return {
    key,
    name: key,
    status,
    reason: null,
    started_on: "2026-09-01",
    days: 60,
    live_return: -0.08,
    live_max_drawdown: -0.15,
    benchmark: "SPY",
    benchmark_return: 0.02,
    excess_return: -0.1,
    drawdown_limit: 0.12,
    drawdown_limit_source: "simulated",
    lag_limit: null,
    breaches: status === "failed" ? ["Fell 15.0% from a high, past the limit (12.0%)."] : [],
    equity: [],
  };
}

export function sweepResult(): SweepResult {
  return {
    parameter: "trend_window",
    years: 5,
    fragile: true,
    verdict: "Fragile: a neighbouring value's Sharpe ratio is 0.60 lower.",
    points: [175, 200, 225].map((value) => ({
      value,
      chosen: value === 200,
      status: "ok",
      reason: null,
      annual_return: value === 200 ? 0.12 : 0.03,
      volatility: 0.15,
      max_drawdown: -0.2,
      sharpe: value === 200 ? 0.8 : 0.2,
    })),
  };
}

export function gridResult(): GridResult {
  const rows = [150, 175, 200, 225, 250];
  const columns = [0.2, 0.25, 0.3, 0.4, 0.5];
  return {
    rows: "trend_window",
    columns: "position_cap",
    years: 5,
    row_values: rows,
    column_values: columns,
    fragile: false,
    verdict: "Robust: the neighbouring cells give similar results.",
    cells: rows.flatMap((row) =>
      columns.map((column) => ({
        row_value: row,
        column_value: column,
        chosen: row === 200 && column === 0.5,
        status: "ok" as const,
        reason: null,
        annual_return: 0.05,
        max_drawdown: -0.2,
        sharpe: row === 150 ? null : (row - 200) / 100,
      })),
    ),
  };
}

export function startResult(): StartResult {
  return {
    years: 3,
    verdict: "Starting in 2024 gives 2.0% a year, starting in 2025 9.0%.",
    points: [
      {
        start: "2023-01-01",
        status: "no_result",
        reason: "Only 10 trading days",
        annual_return: null,
        max_drawdown: null,
        sharpe: null,
      },
      {
        start: "2024-01-01",
        status: "ok",
        reason: null,
        annual_return: 0.02,
        max_drawdown: -0.3,
        sharpe: 0.1,
      },
      {
        start: "2025-01-01",
        status: "ok",
        reason: null,
        annual_return: 0.09,
        max_drawdown: -0.1,
        sharpe: 0.7,
      },
    ],
  };
}
