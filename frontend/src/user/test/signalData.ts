import type { SignalVote } from "@/user/api/client";

export function signalVote(
  indicator: string,
  group: number,
  vote: number | null,
  representative = false,
  horizon = 20,
  family: SignalVote["family"] = "trend",
): SignalVote {
  return {
    indicator,
    label: indicator.toUpperCase(),
    family,
    columns: ["close"],
    reading: "trend",
    method: "standard",
    significance: 1.96,
    horizon,
    bars: horizon,
    rule: "Positive above, negative below.",
    group,
    representative,
    correlation: representative ? null : 0.8,
    coverage: 0.9,
    vote,
    values: { close: 100 },
  };
}
