import type { TargetMethod, TargetSet } from "@/user/api/client";
import type { Point } from "@/user/lib/indicators";

export const DEFAULT_HORIZONS = [2, 4, 8, 16];
export const CONFIDENCES = [0.5, 0.68, 0.8, 0.9, 0.95];

export const METHODS: Record<TargetMethod, { label: string; description: string }> = {
  volatility: {
    label: "Volatility band",
    description:
      "No view on direction: an interval around today's close as wide as the expected volatility " +
      "(GARCH forecast, or EWMA / Yang-Zhang when GARCH is missing), growing with the square root " +
      "of the horizon. Buy at the lower bound, sell at the upper.",
  },
  trend: {
    label: "Trend band",
    description:
      "The volatility band, centred on the 20-bar regression trend extended forward and shrunk " +
      "by how straight that trend is (R²).",
  },
  atr: {
    label: "ATR band",
    description:
      "Keltner-style: the close plus or minus a multiple of the 14-bar average true range, " +
      "scaled by the square root of the horizon.",
  },
};

export interface TargetCone {
  expected: Point[];
  buy: Point[];
  sell: Point[];
}

/** Lines from the analysis close to each horizon's expected, buy and sell prices. */
export function targetCone(targets: TargetSet): TargetCone {
  const start = { time: targets.as_of, value: targets.close };
  const points = (pick: (target: TargetSet["targets"][number]) => number): Point[] => [
    start,
    ...targets.targets.map((target) => ({ time: target.target_date, value: pick(target) })),
  ];
  return {
    expected: points((target) => target.expected),
    buy: points((target) => target.buy),
    sell: points((target) => target.sell),
  };
}

/** Share of past targets whose realized close stayed inside the interval. */
export function hitRate(targets: TargetSet): { hits: number; known: number } {
  const known = targets.targets.filter((target) => target.within !== null);
  return { hits: known.filter((target) => target.within).length, known: known.length };
}
