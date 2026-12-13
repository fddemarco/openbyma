import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import SourceCompare from "@/user/components/SourceCompare.vue";
import { api, type Comparison } from "@/user/api/client";

const added: { title: unknown }[] = [];

vi.mock("lightweight-charts", () => ({
  LineSeries: "Line",
  CrosshairMode: { Normal: 0 },
  createChart: () => ({
    addSeries: (_kind: string, options: { title: unknown }) => {
      added.push({ title: options.title });
      return { setData: vi.fn() };
    },
    remove: vi.fn(),
    timeScale: () => ({ fitContent: vi.fn() }),
  }),
}));

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn() },
}));

const point = [{ trade_date: "2026-12-04", value: 1 }];
const COMPARISON: Comparison = {
  byma_symbol: "AAPL",
  us_symbol: "AAPL",
  name: "Apple",
  ratio: 20,
  series: [
    { key: "byma_ars", label: "BYMA (pesos)", currency: "ARS", points: point },
    { key: "nyse", label: "US", currency: "USD", points: point },
    { key: "byma_usd", label: "BYMA D x ratio", currency: "USD", points: point },
    { key: "implied_ccl", label: "Implied CCL", currency: "ARS", points: [] },
  ],
};

beforeEach(() => {
  added.length = 0;
  vi.mocked(api.GET).mockReset();
});

async function renderCompare() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(SourceCompare, { props: { symbol: "AAPL" }, global: { plugins: [router] } });
}

it("switches between the sources", async () => {
  vi.mocked(api.GET).mockResolvedValue({ data: COMPARISON } as never);
  await renderCompare();
  expect(await screen.findByText(/20 CEDEARs per share/)).toBeTruthy();
  expect(added.map((entry) => entry.title)).toEqual(["US", "BYMA D x ratio"]);
  added.length = 0;
  await fireEvent.click(screen.getByRole("button", { name: "BYMA" }));
  expect(added.map((entry) => entry.title)).toEqual(["BYMA (pesos)"]);
  await fireEvent.click(screen.getByRole("button", { name: "Implied CCL" }));
  expect(screen.getByText(/No data for this view yet/)).toBeTruthy();
});

it("stays hidden for tickers that are not CEDEARs", async () => {
  vi.mocked(api.GET).mockResolvedValue({ error: { detail: "not mapped" } } as never);
  await renderCompare();
  await Promise.resolve();
  expect(screen.queryByRole("group", { name: "Source" })).toBeNull();
});
