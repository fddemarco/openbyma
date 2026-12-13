import { fireEvent, render, screen, within } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import { resetWatchlist } from "@/user/lib/watchlist";
import { CATALOG, bar } from "@/user/test/indicatorData";
import IndicatorsView from "@/user/views/IndicatorsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), DELETE: vi.fn() },
}));

const rows = [
  bar("GGAL", { rsi_14: 40, avg_turnover_20: 5e9, trend_regime: "uptrend" }),
  bar("YPFD", { rsi_14: 75, avg_turnover_20: 9e9, panel: "general-equity" }),
];

beforeEach(() => {
  resetWatchlist();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/indicators/catalog") return { data: CATALOG };
    if (path === "/api/instruments/tracked")
      return { data: [{ symbol: "GGAL", market: "byma", held: true, watched_id: null }] };
    return { data: rows };
  }) as never);
  vi.mocked(api.POST).mockResolvedValue({ data: {} } as never);
});

async function renderView(query = "", expected = "GGAL") {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/indicators", component: IndicatorsView },
      { path: "/indicators/:symbol", component: { template: "<div />" } },
      { path: "/compare", component: { template: "<div />" } },
    ],
  });
  await router.push(`/indicators${query}`);
  render(IndicatorsView, { global: { plugins: [router] } });
  await screen.findByText(expected);
  return router;
}

function tickers(): string[] {
  return screen
    .getAllByRole("row")
    .slice(1)
    .map((row) => within(row).getAllByRole("link")[0]?.textContent ?? "");
}

it("lists the latest bar per ticker, most liquid first, linked to the ticker page", async () => {
  await renderView();
  expect(tickers()).toEqual(["YPFD", "GGAL"]);
  expect(screen.getByRole("link", { name: "GGAL" }).getAttribute("href")).toBe(
    "/indicators/GGAL?settlement=24HS",
  );
  expect(screen.getByText(/Uptrend/)).toBeTruthy();
});

it("sorts by a column and keeps the sort in the URL", async () => {
  const router = await renderView();
  await fireEvent.click(screen.getByRole("button", { name: "Sort by RSI 14" }));
  await vi.waitFor(() => expect(router.currentRoute.value.query.sort).toBe("rsi_14"));
  expect(tickers()).toEqual(["YPFD", "GGAL"]);
  await fireEvent.click(screen.getByRole("button", { name: "Sort by RSI 14" }));
  await vi.waitFor(() => expect(tickers()).toEqual(["GGAL", "YPFD"]));
});

it("filters by panel and search from the URL", async () => {
  await renderView("?panel=general-equity", "YPFD");
  expect(tickers()).toEqual(["YPFD"]);
});

it("explains every indicator column from its name", async () => {
  await renderView();
  await fireEvent.click(screen.getByRole("button", { name: "RSI 14" }));
  expect(screen.getByRole("dialog", { name: /RSI 14/ }).textContent).toContain(
    "Above 70 overbought.",
  );
});

it("filters to My instruments and watches a ticker from the table", async () => {
  const router = await renderView();
  await fireEvent.click(screen.getByLabelText("My instruments only"));
  await vi.waitFor(() => expect(router.currentRoute.value.query.mine).toBe("1"));
  await vi.waitFor(() => expect(tickers()).toEqual(["GGAL"]));
  await fireEvent.click(screen.getByLabelText("My instruments only"));
  await vi.waitFor(() => expect(tickers()).toEqual(["YPFD", "GGAL"]));

  await fireEvent.click(screen.getByRole("button", { name: "Watch YPFD" }));
  expect(api.POST).toHaveBeenCalledWith("/api/instruments/watch", {
    body: { symbol: "YPFD", market: "byma", note: "" },
  });
});

it("compares the ticked tickers", async () => {
  const router = await renderView();
  const compare = screen.getByRole("button", { name: "Compare (0)" }) as HTMLButtonElement;
  expect(compare.disabled).toBe(true);
  await fireEvent.click(screen.getByRole("checkbox", { name: "Pick YPFD to compare" }));
  await fireEvent.click(screen.getByRole("checkbox", { name: "Pick GGAL to compare" }));
  await fireEvent.click(screen.getByRole("button", { name: "Compare (2)" }));
  await vi.waitFor(() =>
    expect(router.currentRoute.value.fullPath).toBe("/compare?symbols=YPFD,GGAL"),
  );
});
