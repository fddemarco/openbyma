import { fireEvent, render, screen } from "@testing-library/vue";
import { describe, expect, it } from "vitest";
import type { CoverageDay } from "@/admin/api/client";
import CoverageMonth from "@/admin/components/CoverageMonth.vue";

const days: CoverageDay[] = [
  {
    date: "2026-11-23",
    weekend: false,
    sources: [
      { source: "byma", status: "closed", tickers: 0, expected: 90, holiday: "Soberania" },
      { source: "yahoo", status: "partial", tickers: 400, expected: 540, holiday: null },
    ],
  },
  {
    date: "2026-11-24",
    weekend: false,
    sources: [
      { source: "byma", status: "missing", tickers: 0, expected: 90, holiday: null },
      { source: "yahoo", status: "complete", tickers: 540, expected: 540, holiday: null },
    ],
  },
];

function renderMonth(selected: string[] = []) {
  return render(CoverageMonth, { props: { year: 2026, month: 11, days, selected } });
}

describe("CoverageMonth", () => {
  it("shows each source's status with an icon and the ticker count", () => {
    const { container } = renderMonth();
    const cell = container.querySelector('[data-date="2026-11-23"]')!;
    expect(cell.querySelector('[data-part="byma"]')!.getAttribute("data-status")).toBe("closed");
    expect(cell.querySelector('[data-part="yahoo"]')!.textContent).toContain("400");
    expect(cell.getAttribute("title")).toContain("BYMA: market closed (Soberania)");
    expect(cell.getAttribute("title")).toContain("NYSE: partial, 400 of ~540 tickers");
  });

  it("emits a plain or an extending selection", async () => {
    const { emitted } = renderMonth(["2026-11-23"]);
    expect(screen.getAllByRole("gridcell", { selected: true })).toHaveLength(1);
    const cell = screen.getByRole("gridcell", { name: /^2026-11-24/ });
    await fireEvent.click(cell);
    await fireEvent.click(cell, { shiftKey: true });
    expect(emitted().select).toEqual([
      ["2026-11-24", false],
      ["2026-11-24", true],
    ]);
  });
});
