import type {
  AlertOptions,
  AlertRule,
  InstrumentLine,
  InstrumentSummary,
  InstrumentsOverview,
} from "@/lib/api/client";

export function instrumentLine(partial: Partial<InstrumentLine> = {}): InstrumentLine {
  return {
    symbol: "GGAL",
    market: "byma",
    name: null,
    status: "held",
    note: "",
    currency: "ARS",
    trade_date: "2026-12-07",
    close: 7500,
    daily_return: 0.012,
    trend: "up",
    above_long_average: true,
    long_average_rising: true,
    from_high: 0,
    signals_positive: 5,
    signals_neutral: 2,
    signals_negative: 1,
    quantity: 100,
    average_cost: 6000,
    target_price: 7000,
    held_since: "2026-07-20",
    market_value: 750000,
    unrealized: 150000,
    unrealized_return: 0.25,
    realized: 0,
    result: 150000,
    alert_rules: 2,
    last_alert: null,
    ...partial,
  };
}

export function overview(): InstrumentsOverview {
  return {
    as_of: "2026-12-07",
    signals_available: true,
    instruments: [
      instrumentLine(),
      instrumentLine({
        symbol: "AAPL",
        status: "closed",
        quantity: 0,
        average_cost: null,
        market_value: null,
        unrealized: null,
        unrealized_return: null,
        realized: 49900,
        result: 49900,
        alert_rules: 1,
        last_alert: {
          id: 1,
          rule_id: 1,
          rule_name: "AAPL: trend turns down",
          condition: "trend_down",
          symbol: "AAPL",
          market_date: "2026-12-07",
          observed: null,
          message: "AAPL: trend turns down (trend down).",
          seen: false,
          created_at: "2026-12-08T10:00:00Z",
        },
      }),
      instrumentLine({
        symbol: "SPY",
        market: "us",
        currency: "USD",
        status: "watching",
        note: "core ETF",
        quantity: 0,
        signals_positive: null,
        signals_neutral: null,
        signals_negative: null,
      }),
    ],
    totals: [
      {
        currency: "ARS",
        cost: 600000,
        market_value: 750000,
        unrealized: 150000,
        realized: 49900,
        result: 199900,
      },
    ],
    closed_trades: [
      {
        symbol: "AAPL",
        trade_date: "2026-10-01",
        quantity: 10,
        price: 15000,
        cost_price: 10000,
        gain: 49900,
        gain_return: 0.499,
        currency: "ARS",
        held_days: 120,
      },
    ],
  };
}

export const ALERT_OPTIONS: AlertOptions = {
  conditions: [
    {
      condition: "price_above",
      label: "Price at or above",
      description: "The latest close reaches the price.",
      scope: "instrument",
      unit: "price",
      default: null,
      needs_position: false,
      needs_signals: false,
    },
    {
      condition: "move_down",
      label: "Day fall of at least",
      description: "The close is this much below the previous close.",
      scope: "instrument",
      unit: "fraction",
      default: 0.05,
      needs_position: false,
      needs_signals: false,
    },
    {
      condition: "strategy_failed",
      label: "Strategy fails its live check",
      description: "A saved strategy breaks its failure rule.",
      scope: "strategy",
      unit: null,
      default: null,
      needs_position: false,
      needs_signals: false,
    },
  ],
  presets: [
    {
      key: "big_fall",
      label: "Day fall of 5%",
      description: "Tell me about a single-day fall of 5% or more.",
      condition: "move_down",
      value: 0.05,
      source: "Weekly summary: notable movers",
    },
  ],
  strategies: [{ key: "mine", name: "My momentum" }],
  signals_available: true,
  mail_configured: true,
  channels: ["email", "telegram"],
};

export function alertRule(partial: Partial<AlertRule> = {}): AlertRule {
  return {
    id: 1,
    name: "GGAL: price at or above 7,000.00",
    condition: "price_above",
    symbol: "GGAL",
    market: "byma",
    strategy_key: null,
    value: 7000,
    email: true,
    enabled: true,
    origin: "ticker",
    created_at: "2026-12-08T10:00:00Z",
    checked_at: null,
    holding: ["GGAL"],
    ...partial,
  };
}

export function instrumentSummary(): InstrumentSummary {
  return {
    line: instrumentLine(),
    tracked: true,
    watched_id: null,
    returns: [
      { days: 5, value: 0.02 },
      { days: 21, value: -0.01 },
      { days: 63, value: 0.1 },
      { days: 252, value: null },
    ],
    thesis: "Banks rerate",
    history: [
      {
        trade_date: "2026-07-20",
        quantity: 100,
        value: 600000,
        cost: 600000,
        realized: 0,
        result: 0,
      },
      {
        trade_date: "2026-07-21",
        quantity: 100,
        value: 610000,
        cost: 600000,
        realized: 0,
        result: 10000,
      },
    ],
    trades: [],
    closed_trades: [],
    rules: [alertRule()],
    events: [],
    signals_available: true,
  };
}
