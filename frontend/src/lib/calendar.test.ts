import { describe, expect, it } from "vitest";
import {
  addMonths,
  bucketRanges,
  daysInMonth,
  formatCompact,
  formatPct,
  isoDate,
  monthGrid,
  shadeBucket,
} from "./calendar";

describe("monthGrid", () => {
  it("starts weeks on Monday and pads the edges", () => {
    const weeks = monthGrid(2026, 10); // Oct 1 2026 is a Thursday
    expect(weeks[0]).toEqual([
      null,
      null,
      null,
      "2026-10-01",
      "2026-10-02",
      "2026-10-03",
      "2026-10-04",
    ]);
    expect(weeks.at(-1)).toEqual([
      "2026-10-26",
      "2026-10-27",
      "2026-10-28",
      "2026-10-29",
      "2026-10-30",
      "2026-10-31",
      null,
    ]);
    expect(weeks.every((w) => w.length === 7)).toBe(true);
  });

  it("handles a month starting on Monday and February", () => {
    expect(monthGrid(2026, 6)[0]![0]).toBe("2026-06-01"); // Monday
    expect(monthGrid(2026, 2).flat().filter(Boolean)).toHaveLength(28);
    expect(monthGrid(2028, 2).flat().filter(Boolean)).toHaveLength(29);
  });

  it("puts a Sunday-starting month's first day in the last column", () => {
    expect(monthGrid(2026, 11)[0]).toEqual([null, null, null, null, null, null, "2026-11-01"]);
  });
});

describe("dates", () => {
  it("formats and counts", () => {
    expect(isoDate(2026, 1, 5)).toBe("2026-01-05");
    expect(daysInMonth(2026, 2)).toBe(28);
    expect(daysInMonth(2026, 12)).toBe(31);
  });

  it("adds months across year boundaries", () => {
    expect(addMonths(2026, 12, 1)).toEqual({ year: 2027, month: 1 });
    expect(addMonths(2026, 1, -1)).toEqual({ year: 2025, month: 12 });
    expect(addMonths(2026, 10, -22)).toEqual({ year: 2024, month: 12 });
    expect(addMonths(2026, 10, 0)).toEqual({ year: 2026, month: 10 });
  });
});

describe("shadeBucket", () => {
  it("is 0 without trading or without a scale", () => {
    expect(shadeBucket(0, 57)).toBe(0);
    expect(shadeBucket(5, 0)).toBe(0);
    expect(shadeBucket(-1, 10)).toBe(0);
  });

  it("maps to 1..4 relative to the busiest day", () => {
    expect(shadeBucket(1, 57)).toBe(1);
    expect(shadeBucket(14, 57)).toBe(1);
    expect(shadeBucket(15, 57)).toBe(2);
    expect(shadeBucket(57, 57)).toBe(4);
    expect(shadeBucket(80, 57)).toBe(4); // clamped
  });
});

describe("bucketRanges", () => {
  it("labels each shade", () => {
    expect(bucketRanges(57)).toEqual(["1–14", "15–28", "29–42", "43–57"]);
    expect(bucketRanges(4)).toEqual(["1", "2", "3", "4"]);
    expect(bucketRanges(0)).toEqual([]);
  });

  it("agrees with shadeBucket at the boundaries", () => {
    const max = 57;
    const ranges = bucketRanges(max);
    ranges.forEach((range, i) => {
      const [lo, hi = lo] = range.split("–").map(Number);
      expect(shadeBucket(lo!, max)).toBe(i + 1);
      expect(shadeBucket(hi!, max)).toBe(i + 1);
    });
  });
});

describe("formatting", () => {
  it("formats signed percents", () => {
    expect(formatPct(0.0145)).toBe("+1.5%");
    expect(formatPct(-0.0116)).toBe("−1.2%");
    expect(formatPct(0)).toBe("0.0%");
    expect(formatPct(null)).toBe("—");
    expect(formatPct(undefined)).toBe("—");
  });

  it("formats compact numbers", () => {
    expect(formatCompact(15820000000)).toBe("15.8B");
    expect(formatCompact(950)).toBe("950");
    expect(formatCompact(null)).toBe("—");
  });
});
