import { fireEvent, render, screen, within } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api, type PairAnalysis, type TickerComparison } from "@/user/api/client";
import { CATALOG, bar } from "@/user/test/indicatorData";
import CompareView from "@/user/views/CompareView.vue";

const chart = vi.hoisted(() => ({ addSeries: vi.fn(), panes: vi.fn() }));

vi.mock("lightweight-charts", () => {
  const series = () => ({ setData: vi.fn(), createPriceLine: vi.fn() });
  chart.addSeries.mockImplementation(series);
  chart.panes.mockReturnValue([]);
  return {
    LineSeries: "Line",
    CrosshairMode: { Normal: 0 },
    LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
    createChart: () => ({
      ...chart,
      remove: vi.fn(),
      timeScale: () => ({ fitContent: vi.fn() }),
      subscribeCrosshairMove: vi.fn(),
    }),
  };
});

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn() },
}));

const points = (values: number[]) =>
  values.map((value, index) => ({ trade_date: `2026-09-0${index + 1}`, value }));

const COMPARISON: TickerComparison = {
  symbols: ["GGAL", "BMA", "NOPE"],
  settlement: "24HS",
  currency: "ARS",
  start: "2026-09-01",
  prices: [
    { symbol: "GGAL", points: points([100, 104, 110]) },
    { symbol: "BMA", points: points([100, 97, 99]) },
  ],
  latest: [bar("GGAL", { rsi_14: 64, vol_cc_20: 0.4 }), bar("BMA", { rsi_14: 41, vol_cc_20: 0.3 })],
  correlations: [{ first: "GGAL", second: "BMA", correlation: 0.72, observations: 2 }],
  fundamental_metrics: [
    {
      key: "trailing_pe",
      label: "P/E (trailing)",
      unit: "ratio",
      better: "lower",
      definition: "Price over earnings.",
    },
  ],
  fundamentals: [
    {
      symbol: "GGAL",
      source_symbol: "GGAL.BA",
      as_of: "2026-09-01",
      name: "Galicia",
      sector: "Financial Services",
      industry: null,
      currency: "ARS",
      values: [{ key: "trailing_pe", value: 6.5 }],
    },
    {
      symbol: "BMA",
      source_symbol: "BMA.BA",
      as_of: "2026-09-01",
      name: "Macro",
      sector: "Financial Services",
      industry: null,
      currency: "ARS",
      values: [{ key: "trailing_pe", value: 4.25 }],
    },
  ],
  comparable_columns: ["rsi_14", "vol_cc_20"],
  missing: ["NOPE"],
  usd_unavailable: false,
};

const PAIR: PairAnalysis = {
  first: "GGAL",
  second: "BMA",
  settlement: "24HS",
  currency: "ARS",
  window: 60,
  stats: {
    observations: 3,
    ratio: 1.11,
    ratio_mean: 1.05,
    gap: 0.057,
    typical_gap: 0.03,
    zscore: 2.4,
    correlation: 0.72,
    beta: 1.1,
    hedge_ratio: 0.9,
    intercept: 0.1,
    spread_zscore: 1.8,
    half_life: 6.2,
    cointegration_pvalue: 0.012,
    relative_strength_20: 0.08,
    relative_strength_60: null,
  },
  points: [
    {
      trade_date: "2026-09-01",
      first: 100,
      second: 100,
      ratio: 1,
      ratio_mean: null,
      ratio_upper: null,
      ratio_lower: null,
      gap: null,
      zscore: null,
      spread: 0,
      correlation: null,
      beta: null,
    },
  ],
};

beforeEach(() => {
  chart.addSeries.mockClear();
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/indicators/catalog") return { data: CATALOG };
    if (path === "/api/compare") return { data: COMPARISON };
    if (path === "/api/compare/indicator")
      return {
        data: {
          column: "rsi_14",
          lines: [
            { symbol: "GGAL", points: points([60, 64]) },
            { symbol: "BMA", points: points([45, 41]) },
          ],
        },
      };
    if (path === "/api/compare/pair") return { data: PAIR };
    return { data: [] };
  }) as never);
});

async function renderView(query: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/compare", component: CompareView },
      { path: "/indicators", component: { template: "<div />" } },
      { path: "/indicators/:symbol", component: { template: "<div />" } },
    ],
  });
  await router.push(`/compare${query}`);
  render(CompareView, { global: { plugins: [router] } });
  return router;
}

function requests(path: string) {
  return vi.mocked(api.GET).mock.calls.filter((call) => call[0] === path);
}

it("asks for tickers when none are picked", async () => {
  await renderView("");
  expect(await screen.findByText(/Add two or more tickers/)).toBeTruthy();
  expect(requests("/api/compare")).toHaveLength(0);
});

it("draws every ticker on the same price and indicator charts", async () => {
  await renderView("?symbols=GGAL,BMA,NOPE");
  await screen.findByText("Indicators side by side");
  expect(requests("/api/compare")[0]?.[1]).toMatchObject({
    params: { query: { symbols: ["GGAL", "BMA", "NOPE"], days: 365, currency: "ARS" } },
  });
  expect(screen.getByText(/No prices for NOPE/)).toBeTruthy();
  const titles = chart.addSeries.mock.calls.map((call) => call[1]?.title).filter(Boolean);
  // Price chart then indicator chart, one line per ticker in each.
  expect(titles.slice(0, 4)).toEqual(["GGAL", "BMA", "GGAL", "BMA"]);
  const colors = chart.addSeries.mock.calls.slice(0, 4).map((call) => call[1].color);
  expect(colors[0]).toBe(colors[2]);
  expect(colors[0]).not.toBe(colors[1]);
});

it("shows the pair readings and its five panes", async () => {
  await renderView("?symbols=GGAL,BMA");
  expect(await screen.findByText(/cointegrated/)).toBeTruthy();
  expect(requests("/api/compare/pair")[0]?.[1]).toMatchObject({
    params: { query: { first: "GGAL", second: "BMA", window: 60 } },
  });
  const panes = chart.addSeries.mock.calls.map((call) => call[2] ?? 0);
  expect(new Set(panes)).toEqual(new Set([0, 1, 2, 3, 4]));
  expect(screen.getByText("2.40")).toBeTruthy();
  expect(screen.getByText("6.2 days")).toBeTruthy();
});

it("marks extremes in the indicator table and the best fundamental", async () => {
  await renderView("?symbols=GGAL,BMA");
  const table = (await screen.findByText("Indicators side by side")).closest("section")!;
  const rsi = within(table).getAllByText("RSI 14")[0]!.closest("tr")!;
  expect(
    within(rsi).getByTitle("Highest of the compared tickers").closest("td")?.textContent,
  ).toContain("64");
  const fundamentals = screen.getByText("Fundamentals").closest("section")!;
  const best = within(fundamentals).getByTitle(/Best of the compared tickers/);
  expect(best.closest("td")?.textContent).toContain("4.25");
  expect(within(fundamentals).getByText(/BMA\.BA/)).toBeTruthy();
});

it("switches the chart indicator from the table and removes tickers", async () => {
  const router = await renderView("?symbols=GGAL,BMA");
  const table = (await screen.findByText("Indicators side by side")).closest("section")!;
  await fireEvent.click(within(table).getByRole("button", { name: "Chart Volatility 20" }));
  await vi.waitFor(() => expect(router.currentRoute.value.query.indicator).toBe("vol_cc_20"));
  await fireEvent.click(screen.getByRole("button", { name: "Remove BMA" }));
  await vi.waitFor(() => expect(router.currentRoute.value.query.symbols).toBe("GGAL"));
});
