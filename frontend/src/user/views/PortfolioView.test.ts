import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import { api, type PortfolioResult, type UniverseTicker } from "@/user/api/client";
import PortfolioView from "@/user/views/PortfolioView.vue";

vi.mock("lightweight-charts", () => ({
  AreaSeries: "Area",
  LineSeries: "Line",
  CrosshairMode: { Normal: 0 },
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
  createChart: () => ({
    addSeries: () => ({ setData: vi.fn() }),
    remove: vi.fn(),
    priceScale: () => ({ applyOptions: vi.fn() }),
    timeScale: () => ({ fitContent: vi.fn() }),
    subscribeCrosshairMove: vi.fn(),
  }),
}));

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn() },
}));

function ticker(symbol: string, included: boolean, reason: string | null = null): UniverseTicker {
  return {
    symbol,
    settlement: "24HS",
    currency: "ARS",
    panel: "leading-equity",
    bars: 120,
    avg_turnover: 2e9,
    traded_share: 1,
    included,
    reason,
  };
}

const UNIVERSE = [
  ticker("GGAL", true),
  ticker("YPFD", true),
  ticker("TINY", false, "turnover below the minimum"),
];

const RESULT: PortfolioResult = {
  start: "2026-06-01",
  end: "2026-10-23",
  observations: 200,
  universe: UNIVERSE,
  benchmark: [{ trade_date: "2026-06-01", value: 1 }],
  experiment: {
    project: "openbyma-portfolio",
    group: "20261025-010000",
    dashboard_url: "http://localhost:7860",
  },
  strategies: [
    {
      strategy: "hrp",
      label: "Hierarchical risk parity",
      weights: [
        { symbol: "GGAL", weight: 0.6 },
        { symbol: "YPFD", weight: 0.4 },
      ],
      metrics: {
        annualized_return: 0.2,
        annualized_volatility: 0.3,
        sharpe: 0.67,
        sortino: 1,
        max_drawdown: 0.1,
        cvar_95: 0.03,
        calmar: 2,
        total_return: 0.08,
      },
      equity: [{ trade_date: "2026-06-01", value: 1.01 }],
      partial_equity: [{ trade_date: "2026-06-02", value: 1.02 }],
      error: null,
    },
    {
      strategy: "max_sharpe",
      label: "Maximum Sharpe",
      weights: [],
      metrics: null,
      equity: [],
      partial_equity: [],
      error: "solver failed",
    },
  ],
};

beforeEach(() => {
  vi.mocked(api.GET).mockImplementation((async (path: string) =>
    path === "/api/portfolio/strategies"
      ? {
          data: [
            { strategy: "hrp", label: "Hierarchical risk parity", description: "Clusters." },
            { strategy: "max_sharpe", label: "Maximum Sharpe", description: "Tangency." },
          ],
        }
      : {
          data: {
            project: "openbyma-portfolio",
            dashboard_url: "http://localhost:7860",
            directory: "/data/trackio",
            command: "make trackio",
          },
        }) as never);
  vi.mocked(api.POST).mockReset();
  vi.mocked(api.POST).mockImplementation((async (path: string) =>
    path === "/api/portfolio/universe" ? { data: UNIVERSE } : { data: RESULT }) as never);
});

async function renderView(query = "") {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/portfolio", component: PortfolioView },
      { path: "/indicators/:symbol", component: { template: "<div />" } },
    ],
  });
  await router.push(`/portfolio${query}`);
  render(PortfolioView, { global: { plugins: [router] } });
  await screen.findByText(/ticker\(s\) included/);
  return router;
}

it("previews the universe with the thresholds from the URL", async () => {
  await renderView("?min_turnover=100000000&min_traded=0.8");
  expect(api.POST).toHaveBeenCalledWith("/api/portfolio/universe", {
    body: expect.objectContaining({ min_avg_turnover: 1e8, min_traded_share: 0.8 }),
  });
  expect(await screen.findByText("2")).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Show excluded" }));
  expect(screen.getByText("✕ turnover below the minimum")).toBeTruthy();
});

it("cancels a pending universe preview when the page closes", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/portfolio", component: PortfolioView }],
  });
  await router.push("/portfolio");
  const { unmount } = render(PortfolioView, { global: { plugins: [router] } });
  await screen.findByText(/ticker\(s\) included/);
  vi.useFakeTimers();
  try {
    await fireEvent.change(screen.getByRole("spinbutton", { name: /Min avg turnover/ }), {
      target: { value: "200" },
    });
    await vi.waitFor(() => expect(router.currentRoute.value.query.min_turnover).toBe("200000000"));
    await nextTick();
    vi.mocked(api.POST).mockClear();
    unmount();
    vi.runAllTimers();
    expect(api.POST).not.toHaveBeenCalled();
  } finally {
    vi.useRealTimers();
  }
});

it("writes a changed threshold to the URL", async () => {
  const router = await renderView();
  const input = screen.getByRole("spinbutton", { name: /Min avg turnover/ });
  await fireEvent.change(input, { target: { value: "200" } });
  await vi.waitFor(() => expect(router.currentRoute.value.query.min_turnover).toBe("200000000"));
});

it("runs the backtest and shows metrics, weights, failures and the experiment", async () => {
  await renderView();
  await fireEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  await screen.findByText("Out-of-sample results");
  expect(screen.getByText("✕ Maximum Sharpe failed: solver failed")).toBeTruthy();
  expect(screen.getAllByText("60.0%").length).toBeGreaterThan(0);
  expect(screen.getByText("20261025-010000")).toBeTruthy();
  expect(screen.getByText(/the last 1 trading days \(2026-06-02 \u2192 2026-06-02\)/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "open it ↗" }).getAttribute("href")).toBe(
    "http://localhost:7860/?project=openbyma-portfolio",
  );
});
