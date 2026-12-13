import { expect, it } from "vitest";
import type { AlertConditionInfo, AlertOptions, AlertRule } from "@/user/api/client";
import {
  conditionsFor,
  formatRuleValue,
  inputToValue,
  unitSuffix,
  isDuplicate,
  presetsFor,
  ruleBody,
  ruleTarget,
  valueToInput,
} from "@/user/lib/alerts";

function info(partial: Partial<AlertConditionInfo>): AlertConditionInfo {
  return {
    condition: "trend_down",
    label: "",
    description: "",
    scope: "instrument",
    unit: null,
    default: null,
    needs_position: false,
    needs_signals: false,
    ...partial,
  };
}

const FRACTION = info({ condition: "move_down", unit: "fraction", default: 0.05 });
const PRICE = info({ condition: "price_above", unit: "price" });
const SIGNALS = info({ condition: "signals_mostly_negative", needs_signals: true });
const COST = info({ condition: "below_cost", unit: "fraction", needs_position: true });
const STRATEGY = info({ condition: "strategy_failed", scope: "strategy" });

const OPTIONS: AlertOptions = {
  conditions: [FRACTION, PRICE, SIGNALS, COST, STRATEGY, info({ condition: "target_hit" })],
  presets: [
    {
      key: "big_fall",
      label: "",
      description: "",
      condition: "move_down",
      value: 0.05,
      source: "",
    },
    {
      key: "signals",
      label: "",
      description: "",
      condition: "signals_mostly_negative",
      value: null,
      source: "",
    },
    {
      key: "below_cost",
      label: "",
      description: "",
      condition: "below_cost",
      value: 0.15,
      source: "",
    },
    {
      key: "target_hit",
      label: "",
      description: "",
      condition: "target_hit",
      value: null,
      source: "",
    },
  ],
  strategies: [],
  signals_available: false,
  mail_configured: false,
  channels: [],
};

it("shows fractions as percent and reads them back", () => {
  expect(valueToInput(FRACTION, 0.05)).toBe("5");
  expect(inputToValue(FRACTION, "12.5")).toBe(0.125);
  expect(inputToValue(FRACTION, " ")).toBeNull();
  expect(inputToValue(PRICE, "abc")).toBeNull();
  expect(inputToValue(SIGNALS, "3")).toBeNull();
  expect(formatRuleValue(FRACTION, 0.25)).toBe("25%");
  expect(formatRuleValue(PRICE, 7000)).toBe("7,000.00");
});

it("words volume multiples and moving-average lengths", () => {
  const spike = info({ condition: "volume_spike", unit: "multiple", default: 3 });
  const average = info({ condition: "below_average", unit: "days", default: 200 });
  expect(unitSuffix(spike)).toBe("x average volume");
  expect(formatRuleValue(spike, 2.5)).toBe("2.5x");
  expect(valueToInput(spike, 3)).toBe("3");
  expect(unitSuffix(average)).toBe("days");
  expect(formatRuleValue(average, 200)).toBe("200 days");
  expect(inputToValue(average, "50")).toBe(50);
});

it("offers only the conditions that fit the target and the data", () => {
  const all = conditionsFor(OPTIONS, { origin: "x" }).map((item) => item.condition);
  expect(all).toEqual(["move_down", "below_cost", "target_hit"]);
  const one = conditionsFor(
    { ...OPTIONS, signals_available: true },
    { symbol: "GGAL", origin: "x" },
  );
  expect(one.map((item) => item.condition)).toContain("price_above");
  expect(one.map((item) => item.condition)).toContain("signals_mostly_negative");
  const strategy = conditionsFor(OPTIONS, { strategyKey: "mine", origin: "x" });
  expect(strategy.map((item) => item.condition)).toEqual(["strategy_failed"]);
});

it("hides presets that can't fire for the instrument", () => {
  expect(presetsFor(OPTIONS).map((preset) => preset.key)).toEqual([
    "big_fall",
    "below_cost",
    "target_hit",
  ]);
  const watched = presetsFor(OPTIONS, undefined, { quantity: 0, target_price: null });
  expect(watched.map((preset) => preset.key)).toEqual(["big_fall"]);
  expect(presetsFor(OPTIONS, ["below_cost"]).map((preset) => preset.key)).toEqual(["below_cost"]);
});

it("builds rule bodies and spots duplicates", () => {
  const body = ruleBody({ symbol: " ggal ", origin: "ticker" }, "price_above", 7000);
  expect(body).toMatchObject({ symbol: "GGAL", market: "byma", origin: "ticker", email: true });
  const strategy = ruleBody(
    { strategyKey: "mine", symbol: "X", origin: "strategy" },
    "strategy_failed",
    null,
  );
  expect(strategy.symbol).toBeNull();
  const rule = { ...body, id: 1, created_at: "", checked_at: null, holding: [] } as AlertRule;
  expect(isDuplicate([rule], body)).toBe(true);
  expect(isDuplicate([rule], { ...body, value: 7100 })).toBe(false);
  expect(ruleTarget(rule)).toBe("GGAL");
  expect(ruleTarget({ symbol: null, strategy_key: null })).toBe("All my instruments");
});
