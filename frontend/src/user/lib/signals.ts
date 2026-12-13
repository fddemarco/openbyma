import type { Family, SignalCount, SignalVote } from "@/user/api/client";
import { FAMILY_LABELS } from "@/user/lib/indicators";

export type Vote = "positive" | "neutral" | "negative" | "missing";

/** Color plus icon plus word, so a vote reads without color too. */
export const VOTE_STYLES: Record<Vote, { tone: string; icon: string; text: string }> = {
  positive: { tone: "text-gain", icon: "\u25b2", text: "Positive" },
  neutral: { tone: "text-ink-2", icon: "\u25cf", text: "Neutral" },
  negative: { tone: "text-loss", icon: "\u25bc", text: "Negative" },
  missing: { tone: "text-ink-3", icon: "\u25cb", text: "No data yet" },
};

export function voteOf(value: number | null | undefined): Vote {
  if (value === 1) return "positive";
  if (value === -1) return "negative";
  if (value === 0) return "neutral";
  return "missing";
}

export interface VoteGroup {
  group: number;
  /** The member whose vote is counted. */
  representative: SignalVote;
  /** The look-alikes it stands for (not counted). */
  members: SignalVote[];
  /** How many members agree with the representative's vote. */
  agreeing: number;
}

/** Votes grouped by look-alikes: counted groups first, by vote (positive, negative, neutral). */
export function groupVotes(votes: SignalVote[]): VoteGroup[] {
  const byGroup = new Map<number, SignalVote[]>();
  for (const vote of votes) byGroup.set(vote.group, [...(byGroup.get(vote.group) ?? []), vote]);
  const order: Record<Vote, number> = { positive: 0, negative: 1, neutral: 2, missing: 3 };
  return [...byGroup.entries()]
    .flatMap(([group, members]) => {
      const representative = members.find((vote) => vote.representative);
      if (!representative) return [];
      const others = members.filter((vote) => vote !== representative);
      return [
        {
          group,
          representative,
          members: others,
          agreeing: others.filter((vote) => vote.vote === representative.vote).length,
        },
      ];
    })
    .sort(
      (left, right) =>
        order[voteOf(left.representative.vote)] - order[voteOf(right.representative.vote)] ||
        left.group - right.group,
    );
}

export type Method = "standard" | "statistical";

export const METHODS: Record<Method, { label: string; summary: string; definition: string }> = {
  standard: {
    label: "Standard",
    summary: "the usual chart-reading rules, as TradingView's Technical Ratings apply them.",
    definition:
      "TradingView's Technical Ratings rules where TradingView rates the indicator (price " +
      "above or below a moving average; RSI below 30 and rising, above 70 and falling; " +
      "Stochastic below 20 with %K above %D; MACD above or below its signal...), and the " +
      "zones in each indicator's catalog entry for the rest.",
  },
  statistical: {
    label: "Statistical",
    summary: "neutral unless the reading is significant at 95% against noise.",
    definition:
      "A reading is neutral unless it is too large to be noise. Distances from an average " +
      "and returns are measured against a random walk with the ticker's own volatility, " +
      "zero-line oscillators (MACD, PPO, TRIX, TSI, force index...) against their own " +
      "typical size over 120 bars, and the vote stays neutral while the z-score is below " +
      "1.96 (95% two-sided). Bounded oscillators and on/off states keep their standard rule.",
  },
};

/** A horizon in bars, with its rough calendar length: "20 bars (about 1 month)". */
export function horizonLabel(bars: number): string {
  if (bars < 21) {
    const weeks = Math.max(1, Math.round(bars / 5));
    return `${bars} bars (about ${weeks} week${weeks === 1 ? "" : "s"})`;
  }
  if (bars < 252) {
    const months = Math.round(bars / 21);
    return `${bars} bars (about ${months} month${months === 1 ? "" : "s"})`;
  }
  const years = Math.round(bars / 252);
  return `${bars} bars (about ${years} year${years === 1 ? "" : "s"})`;
}

export interface FamilySection {
  family: Family;
  label: string;
  groups: VoteGroup[];
}

/** Groups by horizon (shortest first), then by family in catalog order. */
export function sectionsOf(votes: SignalVote[]): { horizon: number; families: FamilySection[] }[] {
  const groups = groupVotes(votes);
  const horizons = [...new Set(groups.map((entry) => entry.representative.horizon))].sort(
    (left, right) => left - right,
  );
  const families = Object.keys(FAMILY_LABELS) as Family[];
  return horizons.map((horizon) => ({
    horizon,
    families: families
      .map((family) => ({
        family,
        label: FAMILY_LABELS[family],
        groups: groups.filter(
          (entry) =>
            entry.representative.horizon === horizon && entry.representative.family === family,
        ),
      }))
      .filter((section) => section.groups.length),
  }));
}

/** Positive minus negative. */
export function balance(row: Pick<SignalCount, "positive" | "negative">): number {
  return row.positive - row.negative;
}

/** The balance as a signed number: "+3", "-2", "0". */
export function formatBalance(value: number): string {
  return value > 0 ? `+${value}` : String(value);
}

/** Width shares (0-100) of the positive, neutral and negative parts of the count bar. */
export function segments(
  row: Pick<SignalCount, "positive" | "neutral" | "negative">,
): Record<Exclude<Vote, "missing">, number> {
  const total = row.positive + row.neutral + row.negative;
  if (!total) return { positive: 0, neutral: 0, negative: 0 };
  return {
    positive: (100 * row.positive) / total,
    neutral: (100 * row.neutral) / total,
    negative: (100 * row.negative) / total,
  };
}

export function describeCounts(row: Pick<SignalCount, "positive" | "neutral" | "negative">) {
  return `${row.positive} positive, ${row.neutral} neutral, ${row.negative} negative`;
}

export const METHOD_TEXT =
  "Many indicators restate each other: the close above its 12-bar EMA, above its 10-bar KAMA " +
  "and above the Parabolic SAR are mostly one fact. Each indicator first gets a vote " +
  "(positive, neutral or negative) under the chosen method. Each vote then goes to the " +
  "horizon nearest its lookback (20, 50 and 200 bars by default: about a month, a quarter " +
  "and a year; set them in the indicators pipeline's params). Votes are only compared " +
  "within the same horizon, family (trend, momentum, volume...) and reading (trend, or " +
  "overbought/oversold, which bets against the trend). Within that grain, votes that move " +
  "together over every ticker and day (average absolute correlation of 0.6 or more) form a " +
  "group, and only one member per group is counted: the one that best stands for the " +
  "others and has data on most bars. Indicators still warming up are left out. Nothing is " +
  "removed: open a ticker to see the counts per horizon, every group and its look-alikes.";
