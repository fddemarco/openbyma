import type { SignalCount, SignalVote } from "@/lib/api/client";

type Horizon = SignalVote["horizon"];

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

export const HORIZON_LABELS: Record<Horizon, { title: string; scope: string }> = {
  short: { title: "Short term", scope: "up to 14 bars: the next days" },
  medium: { title: "Medium term", scope: "15 to 60 bars: the next weeks" },
  long: { title: "Long term", scope: "more than 60 bars: the regime" },
};

const HORIZON_ORDER: Horizon[] = ["short", "medium", "long"];

/** ``groupVotes`` split by horizon, short term first; horizons without votes are left out. */
export function groupsByHorizon(votes: SignalVote[]): { horizon: Horizon; groups: VoteGroup[] }[] {
  const groups = groupVotes(votes);
  return HORIZON_ORDER.map((horizon) => ({
    horizon,
    groups: groups.filter((entry) => entry.representative.horizon === horizon),
  })).filter((entry) => entry.groups.length);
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
  "(positive, neutral or negative) from the reading its catalog entry describes. Votes are " +
  "only compared within the same grain: the same horizon (short, up to 14 bars; medium, 15 to " +
  "60; long, more than 60) and the same reading (trend, or overbought/oversold, which bets " +
  "against the trend). Within a grain, votes that move together over every ticker and day " +
  "(average absolute correlation of 0.6 or more) form a group, and only one member per group " +
  "is counted: the one that best stands for the others and has data on most bars. Nothing is " +
  "removed: open a ticker to see the counts per horizon, every group and the look-alikes " +
  "behind each counted vote.";
