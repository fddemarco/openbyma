import { render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/lib/api/client";
import { comparison, detail } from "@/test/portfolioData";
import StrategiesView from "@/views/StrategiesView.vue";

vi.mock("lightweight-charts", () => ({
  createChart: vi.fn(() => ({
    addSeries: vi.fn(() => ({ setData: vi.fn() })),
    timeScale: () => ({ fitContent: vi.fn() }),
    remove: vi.fn(),
  })),
  LineSeries: "LineSeries",
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
}));

vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api: { GET: vi.fn() },
}));

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) =>
    path === "/api/strategies"
      ? { data: [detail("buy-and-hold", "Buy and hold"), detail("trend", "Trend")] }
      : { data: comparison() }) as never);
});

it("compares the strategies and says why one has no result", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(StrategiesView, { global: { plugins: [router] } });
  expect(
    await screen.findByText("No result: No holdings with a dollar price history."),
  ).toBeTruthy();
  const link = screen.getByRole("link", { name: "Buy and hold" });
  expect(link.getAttribute("href")).toBe("/strategies/buy-and-hold");
  expect(screen.getAllByText("+12.0%").length).toBeGreaterThan(0);
  expect(screen.getAllByText("SPY (benchmark)").length).toBeGreaterThan(0);
  expect(vi.mocked(api.GET)).toHaveBeenCalledWith("/api/strategies/compare", {
    params: { query: { years: 5 } },
  });
});
