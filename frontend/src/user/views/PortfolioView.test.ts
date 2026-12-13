import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import {
  api,
  type PortfolioResult,
  type RiskMeasureInfo,
  type UniverseTicker,
} from "@/user/api/client";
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
        cdar_95: 0.05,
        calmar: 2,
        total_return: 0.08,
      },
      equity: [{ trade_date: "2026-06-01", value: 1.01 }],
      partial_equity: [{ trade_date: "2026-06-02", value: 1.02 }],
      risk: null,
      error: null,
    },
    {
      strategy: "max_sharpe",
      label: "Maximum Sharpe",
      weights: [],
      metrics: null,
      equity: [],
      partial_equity: [],
      risk: null,
      error: "solver failed",
    },
  ],
};

function measure(name: RiskMeasureInfo["measure"], limits: number[]): RiskMeasureInfo {
  const profiles = ["conservative", "moderate", "aggressive"] as const;
  return {
    measure: name,
    label:
      name === "volatility" ? "Volatility / yr" : name === "cvar" ? "CVaR 95 / day" : "CDaR 95",
    method: `${name} method`,
    definition: `${name} definition`,
    interpretation: `${name} interpretation`,
    references: [{ title: `${name} paper`, url: `https://doi.org/${name}` }],
    presets: profiles.map((profile, index) => ({
      profile,
      label: profile[0]!.toUpperCase() + profile.slice(1),
      limit: limits[index]!,
    })),
  };
}

const MEASURES = [
  measure("volatility", [0.35, 0.45, 0.6]),
  measure("cvar", [0.035, 0.045, 0.06]),
  measure("cdar", [0.12, 0.2, 0.3]),
];

beforeEach(() => {
  vi.mocked(api.GET).mockImplementation((async (path: string) =>
    path === "/api/portfolio/strategies"
      ? {
          data: [
            {
              strategy: "hrp",
              label: "Hierarchical risk parity",
              description: "Clusters.",
              enforces_cap: false,
              needs_cap: false,
            },
            {
              strategy: "max_sharpe",
              label: "Maximum Sharpe",
              description: "Tangency.",
              enforces_cap: true,
              needs_cap: false,
            },
            {
              strategy: "max_return_capped",
              label: "Max return under the risk cap",
              description: "Needs a cap.",
              enforces_cap: true,
              needs_cap: true,
            },
          ],
        }
      : path === "/api/portfolio/risk-measures"
        ? { data: MEASURES }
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

it("picks a risk profile, keeps it across measures and sends the cap", async () => {
  const router = await renderView();
  const capped = await screen.findByRole("checkbox", { name: /Max return under the risk cap/ });
  expect((capped as HTMLInputElement).disabled).toBe(true);
  expect(screen.getByRole("radio", { name: /None/ }).getAttribute("aria-checked")).toBe("true");

  await fireEvent.click(screen.getByRole("radio", { name: /Moderate/ }));
  await vi.waitFor(() => expect(router.currentRoute.value.query.risk_limit).toBe("0.45"));
  expect(screen.getByTestId("risk-marker")).toBeTruthy();
  expect((capped as HTMLInputElement).disabled).toBe(false);

  await fireEvent.click(screen.getByRole("radio", { name: "CDaR 95" }));
  await vi.waitFor(() =>
    expect(router.currentRoute.value.query).toMatchObject({ risk: "cdar", risk_limit: "0.2" }),
  );
  expect(screen.getByRole("radio", { name: /Moderate/ }).getAttribute("aria-checked")).toBe("true");
  expect(screen.getByRole("link", { name: "cdar paper" }).getAttribute("href")).toBe(
    "https://doi.org/cdar",
  );

  await fireEvent.change(screen.getByRole("spinbutton", { name: /Limit/ }), {
    target: { value: "25" },
  });
  await vi.waitFor(() => expect(router.currentRoute.value.query.risk_limit).toBe("0.25"));
  expect(screen.getByText(/Custom limit/)).toBeTruthy();

  await fireEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  expect(api.POST).toHaveBeenCalledWith("/api/portfolio/optimize", {
    body: expect.objectContaining({ risk_cap: { measure: "cdar", limit: 0.25 } }),
  });
});

it("colors each strategy's risk by profile against the cap", async () => {
  const hrp = RESULT.strategies[0]!;
  const capped: PortfolioResult = {
    ...RESULT,
    strategies: [
      {
        ...hrp,
        risk: {
          measure: "volatility",
          limit: 0.45,
          enforced: false,
          realized: 0.52,
          breached: true,
          windows: 9,
          windows_over_cap: 4,
        },
      },
      {
        ...hrp,
        strategy: "max_sharpe",
        label: "Maximum Sharpe",
        risk: {
          measure: "volatility",
          limit: 0.45,
          enforced: true,
          realized: 0.3,
          breached: false,
          windows: 9,
          windows_over_cap: 0,
        },
      },
    ],
  };
  vi.mocked(api.POST).mockImplementation((async (path: string) =>
    path === "/api/portfolio/universe" ? { data: UNIVERSE } : { data: capped }) as never);
  await renderView("?risk_limit=0.45");
  await fireEvent.click(screen.getByRole("button", { name: "Run backtest" }));
  await screen.findByText("Risk vs cap");
  const over = screen.getByText(/52.0% \u00b7/);
  expect(over.textContent).toContain("Aggressive");
  expect(over.className).toContain("text-danger");
  const under = screen.getByText(/30.0% \u00b7 Conservative/);
  expect(under.textContent).toContain("Conservative");
  expect(under.className).toContain("text-ok");
  expect(screen.getByText(/not capped \u00b7 over on 4 of 9 rebalances/)).toBeTruthy();
  expect(screen.getByText(/\u2715 over the cap/)).toBeTruthy();
});
