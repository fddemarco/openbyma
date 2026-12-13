import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import { backtest, comparison, detail } from "@/user/test/portfolioData";
import StrategiesView from "@/user/views/StrategiesView.vue";

vi.mock("lightweight-charts", () => ({
  createChart: vi.fn(() => ({
    addSeries: vi.fn(() => ({ setData: vi.fn() })),
    timeScale: () => ({ fitContent: vi.fn() }),
    remove: vi.fn(),
  })),
  LineSeries: "LineSeries",
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
}));

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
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

it("ranks by drawdown first and can rank by return", async () => {
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/strategies")
      return { data: [detail("calm", "Calm"), detail("wild", "Wild")] };
    const data = comparison();
    const calm = backtest("calm", "Calm");
    const wild = backtest("wild", "Wild");
    calm.metrics!.max_drawdown = -0.05;
    wild.metrics!.max_drawdown = -0.4;
    wild.metrics!.annual_return = 0.3;
    data.results = [wild, calm];
    return { data };
  }) as never);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(StrategiesView, { global: { plugins: [router] } });
  await screen.findByRole("link", { name: "Calm" });
  const names = () =>
    [...screen.getByTestId("comparison").querySelectorAll("tbody tr td:first-child a")].map(
      (link) => link.textContent?.trim(),
    );
  expect(names()).toEqual(["Calm", "Wild"]);
  await fireEvent.update(screen.getByLabelText("Rank by"), "annual_return");
  expect(names()).toEqual(["Wild", "Calm"]);
  expect(screen.getAllByText("42%").length).toBe(3);
});
