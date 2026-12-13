import { fireEvent, render, screen, within } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import { overview } from "@/user/test/instrumentData";
import InstrumentsView from "@/user/views/InstrumentsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn() },
}));

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.POST).mockReset();
  vi.mocked(api.GET).mockResolvedValue({ data: overview() } as never);
  vi.mocked(api.POST).mockResolvedValue({ data: {} } as never);
});

async function renderView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(InstrumentsView, { global: { plugins: [router] } });
  await screen.findByText("GGAL");
  return router;
}

it("lists holdings, sold and watched instruments with results and signals", async () => {
  await renderView();
  const table = screen.getByTestId("instruments");
  const rows = within(table).getAllByRole("row");
  expect(rows).toHaveLength(4);
  expect(within(rows[1]!).getAllByText("ARS 150,000")).toHaveLength(2);
  expect(
    within(rows[1]!).getByLabelText("5 positive, 2 neutral, 1 negative indicators"),
  ).toBeTruthy();
  expect(within(rows[2]!).getByText("Fired 2026-12-07")).toBeTruthy();
  expect(within(rows[3]!).getByText("core ETF")).toBeTruthy();
  expect(screen.getAllByText("ARS 199,900").length).toBeGreaterThan(0);
  expect(within(screen.getByTestId("closed")).getByText("120 d")).toBeTruthy();
});

it("shows prices and the total held in dollars at the MEP rate", async () => {
  await renderView();
  const rate = screen.getByTestId("dollar-rate");
  expect(rate.textContent).toContain("US$ 500");
  expect(rate.textContent).toContain("1,500.00");
  expect(rate.textContent).toContain("CCL 1,520.00");
  const [ggal] = screen.getAllByTestId("usd-close");
  expect(ggal!.textContent).toContain("US$ 5.00");
  expect(ggal!.textContent).toContain("\u22120.3%");
});

it("shows costs and results in dollars at the MEP of each trade's day", async () => {
  await renderView();
  const totals = screen.getByTestId("totals");
  expect(within(totals).getByText("Everything, in dollars")).toBeTruthy();
  expect(within(totals).getByText("US$ 1,600")).toBeTruthy();
  const results = screen.getAllByTestId("usd-result");
  expect(results.map((cell) => cell.textContent)).toEqual([
    expect.stringContaining("US$ 50"),
    expect.stringContaining("US$ 42"),
  ]);
  expect(within(screen.getByTestId("closed")).getByText("US$ 42")).toBeTruthy();
});

it("filters by status and opens the Summary tab on click", async () => {
  const router = await renderView();
  await fireEvent.click(screen.getByRole("tab", { name: /Sold/ }));
  expect(within(screen.getByTestId("instruments")).getAllByRole("row")).toHaveLength(2);
  await fireEvent.click(within(screen.getByTestId("instruments")).getByText("AAPL"));
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(router.currentRoute.value.fullPath).toBe("/indicators/AAPL?tab=summary");
});

it("adds an instrument to the watchlist", async () => {
  await renderView();
  await fireEvent.update(screen.getByLabelText("Watch an instrument"), "ypfd");
  await fireEvent.click(screen.getByRole("button", { name: "Watch" }));
  expect(api.POST).toHaveBeenCalledWith("/api/instruments/watch", {
    body: { symbol: "ypfd", market: "byma", note: "" },
  });
});
