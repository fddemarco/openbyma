import { fireEvent, render, screen, waitFor } from "@testing-library/vue";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type SummaryTemplate } from "@/user/api/client";
import SummaryView from "@/user/views/SummaryView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

function template(): SummaryTemplate {
  return {
    subject: "Weekly {date}",
    intro: "",
    sections: [
      { kind: "overview", enabled: true, title: "Markets", limit: 10 },
      { kind: "notable", enabled: true, title: "Movers", limit: 8 },
    ],
    criteria: {
      horizons: [10, 50, 100, 200],
      benchmarks: ["SPY"],
      min_dollar_volume: 1e8,
      include_etfs: false,
      notable_by: "move",
      notable_horizon: 10,
      correlation_window: 120,
      group_correlation: 0.75,
      divergence_horizon: 10,
      divergence_correlation: 0.8,
      divergence_max_correlation: 0.97,
      divergence_min_z: 2,
      earnings_lookback_days: 7,
      earnings_ahead_days: 14,
      spread_min_turnover: 1e7,
      portfolio: {
        route_max_gap: 0.03,
        dividend_min_yield: 2,
        dividend_withholding: 0.3,
        dividend_local_tax: 0,
        consensus_haircut: 0.15,
      },
      strategy_years: 1,
      trend_from_high: 0.25,
    },
    profiles: [
      {
        key: "banks",
        label: "Banks",
        sectors: ["Financial Services"],
        industry_words: ["Bank"],
        min_revenue_growth: null,
        checks: [{ metric: "price_to_book", comparison: "max", value: 1.5 }],
      },
    ],
  };
}

const PREVIEW = {
  summary: { as_of: "2026-12-04", subject: "Weekly", intro: "", horizons: [10], sections: [] },
  rendered: { subject: "Weekly", html: "<p>hi</p>", text: "hi", words: 1200, minutes: 6 },
};

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) =>
    path === "/api/summary/template"
      ? { data: template() }
      : {
          data: {
            metrics: { price_to_book: "Price / book", trailing_pe: "P/E (trailing)" },
            mail_configured: true,
            recipients: ["me@example.com"],
          },
        }) as never);
  vi.mocked(api.POST).mockReset();
  vi.mocked(api.POST).mockImplementation((async (path: string) =>
    path === "/api/summary/preview"
      ? { data: PREVIEW }
      : { data: { subject: "Weekly", recipients: ["me@example.com"], minutes: 6 } }) as never);
  vi.mocked(api.PUT).mockReset();
  vi.mocked(api.PUT).mockImplementation((async (_path: string, init: { body: unknown }) => ({
    data: init.body,
  })) as never);
});

afterEach(() => vi.useRealTimers());

it("previews, reorders and saves the template", async () => {
  render(SummaryView);
  expect(await screen.findByTestId("reading-time")).toHaveProperty(
    "textContent",
    expect.stringContaining("about 6 minutes to read"),
  );
  expect(screen.getByRole("button", { name: "Saved" })).toHaveProperty("disabled", true);

  await fireEvent.click(screen.getByRole("button", { name: "Move Movers up" }));
  await fireEvent.click(screen.getByRole("button", { name: "Save template" }));
  const body = vi.mocked(api.PUT).mock.calls[0]![1] as { body: SummaryTemplate };
  expect(body.body.sections.map((section) => section.kind)).toEqual(["notable", "overview"]);
  expect(await screen.findByRole("status")).toHaveProperty(
    "textContent",
    expect.stringContaining("Saved"),
  );
});

it("edits criteria in display units and refreshes the preview", async () => {
  render(SummaryView);
  await screen.findByTestId("reading-time");
  await fireEvent.click(screen.getByRole("tab", { name: "Criteria" }));
  const volume = screen.getByLabelText("Min. US dollars traded per day (millions)");
  expect((volume as HTMLInputElement).value).toBe("100");
  await fireEvent.update(volume, "250");
  await fireEvent.change(volume);
  vi.advanceTimersByTime(700);
  await waitFor(() => {
    const calls = vi.mocked(api.POST).mock.calls as unknown as [
      string,
      { body: SummaryTemplate },
    ][];
    const last = calls.filter(([path]) => path === "/api/summary/preview").at(-1)!;
    expect(last[1].body.criteria.min_dollar_volume).toBe(250e6);
  });
});

it("edits a fundamentals check and sends the saved template", async () => {
  render(SummaryView);
  await screen.findByTestId("reading-time");
  await fireEvent.click(screen.getByRole("tab", { name: "Fundamentals" }));
  await fireEvent.click(screen.getByRole("button", { name: "Add check" }));
  expect(screen.getByLabelText("Metric 2 of banks")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Remove check 2" }));
  await fireEvent.click(screen.getByRole("button", { name: "Send now" }));
  expect(await screen.findByRole("status")).toHaveProperty(
    "textContent",
    expect.stringContaining("me@example.com"),
  );
});
