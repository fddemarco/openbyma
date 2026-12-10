import { describe, expect, it } from "vitest";
import {
  blankHolding,
  formatPoints,
  formatShare,
  formatUsd,
  optionalNumber,
  targetsTotal,
} from "@/user/lib/holdings";

describe("holdings helpers", () => {
  it("formats amounts and shares", () => {
    expect(formatUsd(12345.6)).toBe("US$ 12,346");
    expect(formatUsd(null)).toBe("-");
    expect(formatShare(0.1234)).toBe("12.3%");
    expect(formatPoints(0.06)).toBe("+6.0 pp");
    expect(formatPoints(-0.021)).toBe("-2.1 pp");
  });

  it("reads optional numbers", () => {
    expect(optionalNumber("")).toBeNull();
    expect(optionalNumber("abc")).toBeNull();
    expect(optionalNumber("25", 100)).toBe(0.25);
  });

  it("adds up the sleeve targets", () => {
    const sleeves = [
      { key: "a", label: "A", target: 0.6 },
      { key: "b", label: "B", target: 0.3 },
    ];
    expect(targetsTotal({ sleeves } as Parameters<typeof targetsTotal>[0])).toBeCloseTo(0.9);
    expect(blankHolding("cash").sleeve).toBe("cash");
  });
});
