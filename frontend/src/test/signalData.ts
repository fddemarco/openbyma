import type { SignalVote } from "@/lib/api/client";

export function signalVote(
  indicator: string,
  group: number,
  vote: number | null,
  representative = false,
  horizon: SignalVote["horizon"] = "short",
): SignalVote {
  return {
    indicator,
    label: indicator.toUpperCase(),
    family: "trend",
    columns: ["close"],
    reading: "trend",
    horizon,
    bars: horizon === "short" ? 12 : 50,
    rule: "Positive above, negative below.",
    group,
    representative,
    correlation: representative ? null : 0.8,
    coverage: 0.9,
    vote,
    values: { close: 100 },
  };
}
