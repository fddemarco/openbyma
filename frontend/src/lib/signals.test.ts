import { describe, expect, it } from "vitest";
import { balance, formatBalance, groupVotes, segments, voteOf } from "@/lib/signals";
import { signalVote } from "@/test/signalData";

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
