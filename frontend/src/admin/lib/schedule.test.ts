import { expect, it } from "vitest";
import { formatMarketTime } from "@/admin/lib/schedule";

it("shows times in Buenos Aires", () => {
  expect(formatMarketTime("2026-12-11T21:30:00Z")).toBe("Fri 11 Dec, 18:30");
  expect(formatMarketTime("2026-12-14T18:30:00-03:00")).toBe("Mon 14 Dec, 18:30");
});
