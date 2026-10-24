import { fireEvent, render, screen } from "@testing-library/vue";
import { describe, expect, it } from "vitest";
import type { CalendarDay } from "@/lib/api/client";
import CalendarMonth from "./CalendarMonth.vue";

function day(date: string, extra: Partial<CalendarDay> = {}): CalendarDay {
  const weekday = new Date(`${date}T12:00:00Z`).getUTCDay();
  return {
    date,
    weekend: weekday === 0 || weekday === 6,
    tickers: 0,
    traded: 0,
    index_close: null,
    index_change: null,
    index_break: false,
    snapshots: 0,
    runs: 0,
    runs_failed: 0,
    runs_with_warnings: 0,
    rows_loaded: 0,
    ...extra,
  };
}

const days = [
  day("2026-10-21", { tickers: 96, traded: 54, index_close: 99530, index_break: true }),
  day("2026-10-22", {
    tickers: 96,
    traded: 54,
    index_close: 97992,
    index_change: -0.0155,
    runs: 3,
    runs_failed: 1,
    runs_with_warnings: 1,
    snapshots: 2,
  }),
  day("2026-10-23", { tickers: 96, traded: 14, index_change: 0.0437 }),
  day("2026-10-24", { runs: 7, runs_with_warnings: 1 }),
  day("2026-10-25"),
  day("2026-10-26"), // weekday without data
];

function cell(date: string) {
  return document.querySelector(`[data-date="${date}"]`) as HTMLElement;
}

function renderMonth(selected: string | null = null) {
  return render(CalendarMonth, {
    props: { year: 2026, month: 10, days, maxTraded: 57, selected, today: "2026-10-24" },
  });
}

describe("CalendarMonth", () => {
  it("renders every day of the month in Monday-first weeks", () => {
    renderMonth();
    expect(screen.getAllByRole("gridcell")).toHaveLength(31);
    expect(screen.getAllByRole("columnheader")[0]!.textContent?.trim()).toBe("Mon");
  });

  it("shades by traded tickers with readable ink", () => {
    renderMonth();
    expect(cell("2026-10-22").style.background).toBe("rgb(13, 54, 107)"); // darkest
    expect(cell("2026-10-22").style.color).toBe("rgb(255, 255, 255)");
    expect(cell("2026-10-23").style.background).toBe("rgb(134, 182, 239)"); // lightest
    expect(cell("2026-10-23").style.color).toBe("rgb(11, 11, 11)");
    expect(cell("2026-10-26").style.background).toBe(""); // no data
  });

  it("shows index moves with direction glyphs and series breaks", () => {
    renderMonth();
    expect(cell("2026-10-22").querySelector('[data-part="index"]')!.textContent).toContain(
      "▼ −1.6%",
    );
    expect(cell("2026-10-23").querySelector('[data-part="index"]')!.textContent).toContain(
      "▲ +4.4%",
    );
    expect(cell("2026-10-21").querySelector('[data-part="index"]')!.textContent).toContain("break");
  });

  it("shows run outcomes as icon + count, never color alone", () => {
    renderMonth();
    const c = cell("2026-10-22");
    expect(c.querySelector('[data-part="ok"]')!.textContent).toBe("✓2");
    expect(c.querySelector('[data-part="failed"]')!.textContent).toBe("✕1");
    expect(c.querySelector('[data-part="warnings"]')!.textContent).toBe("⚠1");
    expect(c.querySelector('[data-part="snapshots"]')!.textContent).toBe("◷2");
    expect(cell("2026-10-24").querySelector('[data-part="failed"]')).toBeNull();
    expect(cell("2026-10-25").querySelector('[data-part="ok"]')).toBeNull();
  });

  it("describes each day for tooltips and screen readers", () => {
    renderMonth();
    expect(cell("2026-10-22").getAttribute("title")).toBe(
      "2026-10-22 · 54 of 96 tickers traded · Merval −1.6% · 2 snapshot(s) · " +
        "3 run(s): 2 ok, 1 failed, 1 with warnings",
    );
    expect(cell("2026-10-25").getAttribute("title")).toBe("2026-10-25 (weekend)");
    expect(cell("2026-10-26").getAttribute("title")).toBe("2026-10-26 · no candles");
    expect(cell("2026-10-05").getAttribute("title")).toBe("2026-10-05"); // not in `days`
  });

  it("emits the clicked date and marks the selection", async () => {
    const { emitted } = renderMonth("2026-10-22");
    expect(cell("2026-10-22").getAttribute("aria-selected")).toBe("true");
    await fireEvent.click(cell("2026-10-23"));
    expect(emitted("select")).toEqual([["2026-10-23"]]);
  });
});
