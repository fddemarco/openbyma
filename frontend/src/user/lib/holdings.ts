/** Pure helpers for the Holdings and Rules pages (no Vue, unit-tested). */
import type { HoldingCreate, Policy, Schemas, TradeCreate } from "@/user/api/client";

export const RULE_SECTIONS: Record<string, string> = {
  allocation: "Your allocation",
  positions: "Your holdings",
  discipline: "Trading discipline",
};

export const KINDS: Record<Schemas["HoldingKind"], string> = {
  byma: "BYMA (pesos)",
  us: "US ticker (dollars)",
  cash: "Cash",
  other: "Other (manual price)",
};

export function blankHolding(sleeve = ""): HoldingCreate {
  return {
    symbol: "",
    kind: "byma",
    sleeve,
    quantity: 0,
    currency: "ARS",
    cost_price: null,
    bought_on: null,
    manual_price: null,
    sector: null,
    target_price: null,
    thesis: "",
  };
}

export function blankTrade(today: string): TradeCreate {
  return {
    trade_date: today,
    symbol: "",
    side: "buy",
    quantity: 0,
    price: 0,
    currency: "ARS",
    fees: 0,
    cost_price: null,
    bought_on: null,
  };
}

export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  return `US$ ${Math.round(value).toLocaleString("en-US")}`;
}

/** Share of a whole: 0.123 -> "12.3%". */
export function formatShare(value: number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  return `${(value * 100).toFixed(1)}%`;
}

/** Difference of shares in points: 0.06 -> "+6.0 pp". */
export function formatPoints(value: number): string {
  return `${value > 0 ? "+" : ""}${(value * 100).toFixed(1)} pp`;
}

/** The sleeve targets add up to 100% (the API refuses the policy otherwise). */
export function targetsTotal(policy: Policy): number {
  return policy.sleeves.reduce((sum, sleeve) => sum + sleeve.target, 0);
}

/** Empty input -> null, else the number (optionally divided by `scale`). */
export function optionalNumber(text: string, scale = 1): number | null {
  if (text.trim() === "") return null;
  const value = Number(text);
  return Number.isFinite(value) ? value / scale : null;
}
