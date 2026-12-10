import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api, type Spread } from "@/user/api/client";
import SpreadsView from "@/user/views/SpreadsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn() },
}));

function spread(symbol: string, gap: number, turnover: number): Spread {
  return {
    byma_symbol: symbol,
    us_symbol: symbol,
    name: null,
    ratio: 10,
    ratio_estimated: symbol === "KO",
    ars_close: 15000,
    ars_turnover: turnover,
    us_close: 10,
    implied_ccl: 15000,
    gap_to_median: gap,
    mep_close: null,
    mep_gap: null,
  };
}

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockResolvedValue({
    data: {
      trade_date: "2026-12-04",
      median_ccl: 1480.5,
      unpriced: 3,
      spreads: [spread("KO", -0.03, 5e7), spread("AAPL", 0.01, 9e8), spread("TINY", 0.2, 1e5)],
    },
  } as never);
});

it("lists liquid CEDEARs cheapest first and searches them", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: SpreadsView }],
  });
  await router.push("/spreads");
  render(SpreadsView, { global: { plugins: [router] } });
  expect(await screen.findByText("1,480.50")).toBeTruthy();
  const links = screen.getAllByRole("link").map((link) => link.textContent?.trim());
  expect(links.filter((text) => ["KO", "AAPL", "TINY"].includes(text ?? ""))).toEqual([
    "KO",
    "AAPL",
  ]);
  expect(screen.getByText(/3 mapped CEDEARs/)).toBeTruthy();
  await fireEvent.update(screen.getByLabelText("Search"), "aap");
  expect(screen.queryByRole("link", { name: "KO" })).toBeNull();
});
