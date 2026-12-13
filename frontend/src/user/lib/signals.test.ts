import { describe, expect, it } from "vitest";
import {
  balance,
  formatBalance,
  groupVotes,
  horizonLabel,
  sectionsOf,
  segments,
  voteOf,
} from "@/user/lib/signals";
import { signalVote } from "@/user/test/signalData";

describe("groupVotes", () => {
  it("puts the counted vote on top of its look-alikes, positives first", () => {
    const groups = groupVotes([
      signalVote("rsi", 2, -1, true),
      signalVote("sma", 1, 0, true),
      signalVote("ema", 1, 0),
      signalVote("psar", 1, 1),
      signalVote("cci", 3, 1, true),
    ]);
    expect(groups.map((entry) => entry.representative.indicator)).toEqual(["cci", "rsi", "sma"]);
    const trend = groups[2];
    expect(trend?.members.map((member) => member.indicator)).toEqual(["ema", "psar"]);
    expect(trend?.agreeing).toBe(1);
  });
});

it("reads votes, including missing data", () => {
  expect([1, 0, -1, null].map(voteOf)).toEqual(["positive", "neutral", "negative", "missing"]);
});

it("computes the balance and the bar's shares", () => {
  const row = { positive: 3, neutral: 1, negative: 0 };
  expect(formatBalance(balance(row))).toBe("+3");
  expect(formatBalance(-2)).toBe("-2");
  expect(segments(row)).toEqual({ positive: 75, neutral: 25, negative: 0 });
  expect(segments({ positive: 0, neutral: 0, negative: 0 }).positive).toBe(0);
});

it("splits the groups by horizon, shortest first, then by family", () => {
  const sections = sectionsOf([
    signalVote("sma_200", 3, 1, true, 200),
    signalVote("ema_12", 1, -1, true),
    signalVote("mfi", 2, 0, true, 20, "volume"),
  ]);
  expect(sections.map((section) => section.horizon)).toEqual([20, 200]);
  expect(sections[0]?.families.map((family) => family.label)).toEqual(["Trend", "Volume"]);
});

it("labels horizons with their calendar length", () => {
  expect(horizonLabel(10)).toBe("10 bars (about 2 weeks)");
  expect(horizonLabel(50)).toBe("50 bars (about 2 months)");
  expect(horizonLabel(252)).toBe("252 bars (about 1 year)");
});
