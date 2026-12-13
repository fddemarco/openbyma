import { describe, expect, it } from "vitest";
import type { CoverageDay, DayStatus } from "@/admin/api/client";
import { countStatuses, datesBetween, gapDates } from "@/admin/lib/coverage";

function day(date: string, byma: DayStatus, yahoo: DayStatus): CoverageDay {
  const source = (key: "byma" | "yahoo", status: DayStatus) => ({
    source: key,
    status,
    tickers: 0,
    expected: 10,
    holiday: null,
  });
  return { date, weekend: false, sources: [source("byma", byma), source("yahoo", yahoo)] };
}

const days = [
  day("2026-11-02", "complete", "complete"),
  day("2026-11-03", "missing", "complete"),
  day("2026-11-04", "complete", "partial"),
  day("2026-11-05", "closed", "missing"),
];

describe("coverage helpers", () => {
  it("lists dates in either order, across months", () => {
    expect(datesBetween("2026-12-01", "2026-11-29")).toEqual([
      "2026-11-29",
      "2026-11-30",
      "2026-12-01",
    ]);
  });

  it("finds gaps per source or for any source", () => {
    expect(gapDates(days, "byma")).toEqual(["2026-11-03"]);
    expect(gapDates(days, "yahoo")).toEqual(["2026-11-04", "2026-11-05"]);
    expect(gapDates(days)).toEqual(["2026-11-03", "2026-11-04", "2026-11-05"]);
  });

  it("counts statuses in a selection", () => {
    expect(countStatuses(days, "byma", ["2026-11-02", "2026-11-03", "2026-11-05"])).toEqual({
      complete: 1,
      missing: 1,
      closed: 1,
    });
  });
});
