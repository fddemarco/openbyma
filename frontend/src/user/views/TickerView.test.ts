import { fireEvent, render, screen, within } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import { CATALOG, TARGETS, bar } from "@/user/test/indicatorData";
import { ALERT_OPTIONS, instrumentSummary } from "@/user/test/instrumentData";
import TickerView from "@/user/views/TickerView.vue";

const chart = vi.hoisted(() => ({
  addSeries: vi.fn(),
  panes: vi.fn(),
}));

vi.mock("lightweight-charts", () => {
  const series = () => ({
    setData: vi.fn(),
    createPriceLine: vi.fn(),
    priceScale: () => ({ applyOptions: vi.fn() }),
  });
  chart.addSeries.mockImplementation(series);
  chart.panes.mockReturnValue([]);
  return {
    CandlestickSeries: "Candlestick",
    HistogramSeries: "Histogram",
    LineSeries: "Line",
    CrosshairMode: { Normal: 0 },
    LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
    createSeriesMarkers: vi.fn(),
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

beforeEach(() => {
  chart.addSeries.mockClear();
  vi.mocked(api.GET).mockClear();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/indicators/catalog") return { data: CATALOG };
    if (path === "/api/indicators/{symbol}/targets") return { data: TARGETS };
    if (path === "/api/instruments/{symbol}") return { data: instrumentSummary() };
    if (path === "/api/alerts/options") return { data: ALERT_OPTIONS };
    return {
      data: {
        symbol: "GGAL",
        settlement: "24HS",
        currency: "ARS",
        panel: "leading-equity",
        has_indicators: true,
        bars: [bar("GGAL", { sma_50: 100, rsi_14: 55, vol_cc_20: 0.31 })],
      },
    };
  }) as never);
});

async function renderView(query = "") {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/indicators", component: { template: "<div />" } },
      { path: "/indicators/:symbol", component: TickerView },
    ],
  });
  await router.push(`/indicators/GGAL${query}`);
  render(TickerView, { global: { plugins: [router] } });
  await screen.findByText("Latest readings");
  return router;
}

function seriesKinds(): string[] {
  return chart.addSeries.mock.calls.map((call) => String(call[0]));
}

it("draws candles, volume, the selected studies and the target cone", async () => {
  await renderView("?overlays=sma_50&panes=rsi_14");
  // Candles, volume, SMA 50, RSI 14, then sell / expected / buy target lines.
  await vi.waitFor(() =>
    expect(seriesKinds()).toEqual([
      "Candlestick",
      "Histogram",
      "Line",
      "Line",
      "Line",
      "Line",
      "Line",
    ]),
  );
  const rsiCall = chart.addSeries.mock.calls[3];
  expect(rsiCall?.[2]).toBe(1);
});

it("toggles a pane through the URL", async () => {
  const router = await renderView("?overlays=&panes=");
  await fireEvent.click(screen.getByRole("checkbox", { name: /RSI 14/ }));
  await vi.waitFor(() => expect(router.currentRoute.value.query.panes).toBe("rsi_14"));
});

it("shows the latest readings with their info and the targets", async () => {
  await renderView();
  expect(screen.getByText("31.0%")).toBeTruthy();
  expect(screen.getByText("Buy and sell targets")).toBeTruthy();
  expect(screen.getByText("2 bars")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Volatility 20" }).length).toBe(1);
});

it("asks for targets with the method, confidence and date in the URL", async () => {
  await renderView("?method=atr&confidence=0.9&as_of=2026-10-01");
  await vi.waitFor(() => {
    const calls = vi.mocked(api.GET).mock.calls as unknown as [string, unknown][];
    const call = calls.find(([path]) => path === "/api/indicators/{symbol}/targets");
    expect(call?.[1]).toMatchObject({
      params: { query: { method: "atr", confidence: 0.9, as_of: "2026-10-01" } },
    });
  });
});

it("shows the Summary tab with results, signals and alerts", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/indicators/:symbol", component: TickerView }],
  });
  await router.push("/indicators/GGAL?tab=summary");
  render(TickerView, { global: { plugins: [router] } });
  expect(await screen.findByText("My results")).toBeTruthy();
  expect(screen.queryByText("Latest readings")).toBeNull();
  expect(screen.getByLabelText("5 positive, 2 neutral, 1 negative indicators")).toBeTruthy();
  expect(screen.getByText(/Thesis: Banks rerate/)).toBeTruthy();
  expect(within(screen.getByTestId("returns-usd")).getByText("\u22124.0%")).toBeTruthy();
  expect(screen.getByText("holds now")).toBeTruthy();
  expect(screen.getByText(/Alert at the sell target/)).toBeTruthy();
  // The result chart: the result line, then the realized line.
  expect(seriesKinds()).toEqual(["Line", "Line"]);
  expect(screen.getByTestId("result-usd").textContent).toContain("US$ 50");
  expect(screen.getByTestId("result-usd").textContent).toContain("average cost US$ 4.50");
  await fireEvent.click(screen.getByRole("tab", { name: "In dollars (MEP)" }));
  expect(screen.getByLabelText("Result over time in USD, 2 days")).toBeTruthy();
  await fireEvent.click(screen.getByRole("tab", { name: "Chart and indicators" }));
  expect(await screen.findByText("Latest readings")).toBeTruthy();
});

it("shows the candles alone when the ticker has no indicators yet", async () => {
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/indicators/catalog") return { data: CATALOG };
    if (path === "/api/indicators/{symbol}/targets")
      return { error: { detail: "No indicators for AAPL 24HS" } };
    return {
      data: {
        symbol: "AAPL",
        settlement: "24HS",
        currency: "ARS",
        panel: "cedears",
        has_indicators: false,
        bars: [bar("AAPL", {})],
      },
    };
  }) as never);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/indicators/:symbol", component: TickerView }],
  });
  await router.push("/indicators/AAPL");
  render(TickerView, { global: { plugins: [router] } });
  expect(await screen.findByTestId("no-indicators")).toBeTruthy();
  expect(screen.queryByText("Latest readings")).toBeNull();
  expect(screen.queryByText("Indicators on the chart")).toBeNull();
  // Candles and volume only, no study series.
  expect(seriesKinds()).toEqual(["Candlestick", "Histogram"]);
});
