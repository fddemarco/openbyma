/** Alerts: rule wording, value units and the add-alert form (no Vue, unit-tested). */
import type {
  AlertConditionInfo,
  AlertOptions,
  AlertPreset,
  AlertRule,
  AlertRuleCreate,
  InstrumentLine,
  Market,
} from "@/user/api/client";
import { api } from "@/user/api/client";

export interface AlertTarget {
  /** One instrument; empty: every instrument on My instruments. */
  symbol?: string;
  market?: Market;
  strategyKey?: string;
  origin: string;
}

/** What the value input shows: fractions as percent. */
export function unitSuffix(info: AlertConditionInfo | undefined): string {
  if (!info?.unit) return "";
  const suffixes: Record<NonNullable<AlertConditionInfo["unit"]>, string> = {
    fraction: "%",
    count: "indicators",
    price: "price",
    multiple: "x average volume",
    days: "days",
  };
  return suffixes[info.unit];
}

/** Stored value -> input text (0.05 -> "5"). */
export function valueToInput(info: AlertConditionInfo | undefined, value: number | null): string {
  if (!info?.unit || value === null || value === undefined) return "";
  return info.unit === "fraction" ? String(+(value * 100).toFixed(4)) : String(value);
}

/** Input text -> stored value ("5" -> 0.05); empty or invalid -> null. */
export function inputToValue(info: AlertConditionInfo | undefined, text: string): number | null {
  if (!info?.unit || text.trim() === "") return null;
  const value = Number(text);
  if (!Number.isFinite(value)) return null;
  return info.unit === "fraction" ? value / 100 : value;
}

/** The rule's value in words: "5%", "7,000.00", "4". */
export function formatRuleValue(
  info: AlertConditionInfo | undefined,
  value: number | null | undefined,
): string {
  if (!info?.unit || value === null || value === undefined) return "";
  if (info.unit === "fraction") return `${+(value * 100).toFixed(2)}%`;
  if (info.unit === "count") return value.toFixed(0);
  if (info.unit === "multiple") return `${value}x`;
  if (info.unit === "days") return `${value.toFixed(0)} days`;
  return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** The conditions that make sense for the target: strategy rules only for a strategy. */
export function conditionsFor(options: AlertOptions, target: AlertTarget): AlertConditionInfo[] {
  const scope = target.strategyKey ? "strategy" : "instrument";
  return options.conditions.filter(
    (info) =>
      info.scope === scope &&
      (!info.needs_signals || options.signals_available) &&
      (info.unit !== "price" || Boolean(target.symbol)),
  );
}

/** Presets usable here, optionally restricted to `keys`. */
export function presetsFor(
  options: AlertOptions,
  keys?: string[],
  line?: Pick<InstrumentLine, "quantity" | "target_price"> | null,
): AlertPreset[] {
  const byCondition = new Map(options.conditions.map((info) => [info.condition, info]));
  return options.presets.filter((preset) => {
    const info = byCondition.get(preset.condition);
    if (keys && !keys.includes(preset.key)) return false;
    if (info?.needs_signals && !options.signals_available) return false;
    if (line && info?.needs_position && !line.quantity) return false;
    if (line && preset.condition === "target_hit" && !line.target_price) return false;
    return true;
  });
}

export function ruleBody(
  target: AlertTarget,
  condition: AlertRuleCreate["condition"],
  value: number | null,
  email = true,
): AlertRuleCreate {
  return {
    name: "",
    condition,
    symbol: target.strategyKey ? null : target.symbol?.trim().toUpperCase() || null,
    market: target.market ?? "byma",
    strategy_key: target.strategyKey ?? null,
    value,
    email,
    enabled: true,
    origin: target.origin,
  };
}

/** Same condition, target and value: adding it again would be a duplicate. */
export function isDuplicate(rules: AlertRule[], body: AlertRuleCreate): boolean {
  return rules.some(
    (rule) =>
      rule.condition === body.condition &&
      (rule.symbol ?? null) === (body.symbol ?? null) &&
      (rule.strategy_key ?? null) === (body.strategy_key ?? null) &&
      (body.value === null || rule.value === body.value),
  );
}

export function ruleTarget(rule: Pick<AlertRule, "symbol" | "strategy_key">): string {
  return rule.strategy_key ?? rule.symbol ?? "All my instruments";
}

let cached: Promise<AlertOptions | null> | null = null;

/** The conditions and presets, fetched once per page load. */
export function loadAlertOptions(refresh = false): Promise<AlertOptions | null> {
  if (!cached || refresh) cached = api.GET("/api/alerts/options").then(({ data }) => data ?? null);
  return cached;
}
