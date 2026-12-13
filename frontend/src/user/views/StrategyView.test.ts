import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import {
  backtest,
  detail,
  gridResult,
  incubation,
  startResult,
  sweepResult,
} from "@/user/test/portfolioData";
import StrategyView from "@/user/views/StrategyView.vue";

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
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

async function open(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/strategies/:key", component: StrategyView },
      { path: "/:any(.*)", component: { template: "<div />" } },
    ],
  });
  await router.push(path);
  render({ template: "<RouterView />" }, { global: { plugins: [router] } });
  return router;
}

beforeEach(() => {
  for (const method of ["GET", "POST", "PUT", "DELETE"] as const)
    vi.mocked(api[method]).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/strategies/{key}") return { data: detail("buy-and-hold", "Buy and hold") };
    if (path === "/api/strategies/{key}/incubation") return { data: incubation("buy-and-hold") };
    return { data: backtest("buy-and-hold", "Buy and hold") };
  }) as never);
  vi.mocked(api.POST).mockImplementation((async (path: string) => {
    if (path === "/api/strategies/sweep") return { data: sweepResult() };
    if (path === "/api/strategies/sweep-grid") return { data: gridResult() };
    if (path === "/api/strategies/sweep-start") return { data: startResult() };
    return { data: backtest("draft", "Draft", false) };
  }) as never);
});

it("explains a predefined strategy and shows its backtest", async () => {
  await open("/strategies/buy-and-hold");
  expect(await screen.findByText("Never rebalance.")).toBeTruthy();
  expect(screen.getByText("Some evidence")).toBeTruthy();
  expect(screen.getByText("A paper (2020)")).toBeTruthy();
  expect((await screen.findAllByText("+12.0%")).length).toBe(2);
  const duplicate = screen.getByRole("link", { name: "Duplicate and edit" });
  expect(duplicate.getAttribute("href")).toBe("/strategies/new?from=buy-and-hold");
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
});

it("duplicates a strategy into an editor with a live preview", async () => {
  await open("/strategies/new?from=buy-and-hold");
  const name = (await screen.findByLabelText("Name")) as HTMLInputElement;
  expect(name.value).toBe("Buy and hold (my version)");
  await fireEvent.update(name, "Sixty forty");
  expect((screen.getByLabelText("Key") as HTMLInputElement).value).toBe("sixty-forty");
  await vi.waitFor(() =>
    expect(vi.mocked(api.POST)).toHaveBeenCalledWith("/api/strategies/preview", expect.anything()),
  );
  expect(
    await screen.findByText("No result: No holdings with a dollar price history."),
  ).toBeTruthy();
});

it("puts risk first and shows the luck-adjusted Sharpe and the benchmark", async () => {
  await open("/strategies/buy-and-hold");
  const metrics = await screen.findByTestId("metrics");
  const labels = [...metrics.querySelectorAll("dt")].map((node) =>
    node.textContent?.replace("Click for details", "").trim(),
  );
  expect(labels[0]).toBe("Max. drawdown");
  expect(labels.indexOf("Max. drawdown")).toBeLessThan(labels.indexOf("Per year"));
  const confidence = screen.getByTestId("confidence");
  expect(confidence.textContent).toContain("42%");
  expect(confidence.textContent).toContain("12 variants");
  expect(screen.getByTestId("relative").textContent).toContain("vs SPY / year");
});

it("shows the live track and its broken failure rule", async () => {
  await open("/strategies/buy-and-hold");
  expect(await screen.findByText("Failure rule broken")).toBeTruthy();
  expect(screen.getByText("Fell 15.0% from a high, past the limit (12.0%).")).toBeTruthy();
});

it("sweeps a rule the strategy uses", async () => {
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/strategies/{key}") {
      const found = detail("trend", "Trend");
      found.strategy.trend_window = 200;
      return { data: found };
    }
    if (path === "/api/strategies/{key}/incubation")
      return { data: incubation("trend", "on_track") };
    return { data: backtest("trend", "Trend") };
  }) as never);
  await open("/strategies/trend");
  const sweep = await screen.findByTestId("sweep");
  expect((screen.getByLabelText("Rule to vary") as HTMLSelectElement).value).toBe("trend_window");
  await fireEvent.click(screen.getByRole("button", { name: "Run sweep" }));
  expect(await screen.findByText(/^Fragile/)).toBeTruthy();
  expect(sweep.textContent).toContain("(chosen)");
  expect(vi.mocked(api.POST)).toHaveBeenCalledWith(
    "/api/strategies/sweep",
    expect.objectContaining({ body: expect.objectContaining({ parameter: "trend_window" }) }),
  );
});

it("sweeps two rules as a heatmap and the start year as a table", async () => {
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/strategies/{key}") {
      const found = detail("trend", "Trend");
      found.strategy.trend_window = 200;
      found.strategy.position_cap = 0.5;
      return { data: found };
    }
    if (path === "/api/strategies/{key}/incubation")
      return { data: incubation("trend", "on_track") };
    return { data: backtest("trend", "Trend") };
  }) as never);
  await open("/strategies/trend");
  const sweep = await screen.findByTestId("sweep");
  await fireEvent.click(screen.getByRole("tab", { name: "Two rules" }));
  expect((screen.getByLabelText("Rule in the columns") as HTMLSelectElement).value).toBe(
    "position_cap",
  );
  await fireEvent.click(screen.getByRole("button", { name: "Run sweep" }));
  expect((await screen.findByTestId("grid-verdict")).textContent).toContain("Robust");
  expect(vi.mocked(api.POST)).toHaveBeenCalledWith(
    "/api/strategies/sweep-grid",
    expect.objectContaining({
      body: expect.objectContaining({ rows: "trend_window", columns: "position_cap" }),
    }),
  );
  await vi.waitFor(() =>
    expect(sweep.querySelectorAll(".mark-rect.role-mark path").length).toBeGreaterThan(0),
  );
  await fireEvent.click(screen.getByRole("tab", { name: "Start year" }));
  await fireEvent.click(screen.getByRole("button", { name: "Run sweep" }));
  expect((await screen.findByTestId("start-verdict")).textContent).toContain("2024");
  expect(sweep.textContent).toContain("No result: Only 10 trading days");
});

it("edits the new rules: weighting, momentum, volatility target, blends, failure rule", async () => {
  await open("/strategies/new?from=buy-and-hold");
  await screen.findByLabelText("Name");
  await fireEvent.update(screen.getByLabelText("Weighting"), "hrp");
  expect(screen.getByLabelText("Risk window")).toBeTruthy();
  await fireEvent.update(screen.getByLabelText("Momentum top"), "2");
  await fireEvent.change(screen.getByLabelText("Momentum top"));
  expect(screen.getByLabelText("Momentum window")).toBeTruthy();
  await fireEvent.update(screen.getByLabelText("Volatility target"), "12");
  await fireEvent.change(screen.getByLabelText("Volatility target"));
  await fireEvent.update(screen.getByLabelText("Failure drawdown"), "25");
  await fireEvent.change(screen.getByLabelText("Failure drawdown"));
  await fireEvent.update(screen.getByLabelText("Universe"), "blend");
  const parts = screen.getByLabelText("Strategies") as HTMLInputElement;
  await fireEvent.update(parts, "calendar-rebalance 50, trend-filter-200 50");
  await fireEvent.change(parts);
  await vi.waitFor(() => {
    const calls = vi.mocked(api.POST).mock.calls as unknown as [
      string,
      { body: Record<string, unknown> },
    ][];
    const body = calls.filter(([path]) => path === "/api/strategies/preview").at(-1)?.[1];
    expect(body?.body).toMatchObject({
      weighting: "hrp",
      momentum_top: 2,
      target_volatility: 0.12,
      failure_drawdown: 0.25,
      universe: "blend",
      components: [
        { key: "calendar-rebalance", weight: 0.5 },
        { key: "trend-filter-200", weight: 0.5 },
      ],
    });
  });
});
