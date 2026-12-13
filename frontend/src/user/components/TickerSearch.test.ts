import { fireEvent, render, screen } from "@testing-library/vue";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import TickerSearch from "@/user/components/TickerSearch.vue";
import { api, type SearchResult } from "@/user/api/client";
import { resetWatchlist } from "@/user/lib/watchlist";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), DELETE: vi.fn() },
}));

function searched(): unknown[][] {
  return vi.mocked(api.GET).mock.calls.filter((call) => call[0] === "/api/search");
}

function result(symbol: string, has_indicators = true): SearchResult {
  return {
    symbol,
    settlement: "24HS",
    panel: "leading-equity",
    currency: "ARS",
    security_type: null,
    name: null,
    local_symbol: null,
    matched: "symbol",
    has_indicators,
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  resetWatchlist();
  for (const method of ["GET", "POST", "DELETE"] as const) vi.mocked(api[method]).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/instruments/tracked")
      return { data: [{ symbol: "GGAL", market: "byma", held: false, watched_id: 3 }] };
    return { data: [result("GGAL"), result("GGALD", false)] };
  }) as never);
  vi.mocked(api.POST).mockResolvedValue({ data: {} } as never);
  vi.mocked(api.DELETE).mockResolvedValue({} as never);
});
afterEach(() => vi.useRealTimers());

async function renderSearch() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", component: { template: "<div />" } },
      { path: "/indicators/:symbol", component: { template: "<div />" } },
    ],
  });
  await router.push("/");
  render(TickerSearch, { global: { plugins: [router] } });
  return router;
}

it("searches by prefix after a pause and opens the ticker with the keyboard", async () => {
  const router = await renderSearch();
  const input = screen.getByRole("combobox");
  await fireEvent.update(input, "gg");
  expect(searched()).toEqual([]);
  await vi.advanceTimersByTimeAsync(200);

  expect(api.GET).toHaveBeenCalledWith("/api/search", {
    params: { query: { q: "gg", limit: 8 } },
  });
  const options = screen.getAllByRole("option");
  expect(options.map((option) => option.textContent)).toEqual([
    expect.stringContaining("GGAL"),
    expect.stringContaining("no data"),
  ]);

  await fireEvent.keyDown(input, { key: "ArrowDown" });
  expect(screen.getAllByRole("option")[1]?.getAttribute("aria-selected")).toBe("true");
  await fireEvent.keyDown(input, { key: "Enter" });
  await vi.waitFor(() =>
    expect(router.currentRoute.value.fullPath).toBe("/indicators/GGALD?settlement=24HS"),
  );
});

it("does not search blank input", async () => {
  await renderSearch();
  await fireEvent.update(screen.getByRole("combobox"), "   ");
  await vi.advanceTimersByTimeAsync(200);
  expect(searched()).toEqual([]);
});

it("watches and unwatches from the results without opening the ticker", async () => {
  const router = await renderSearch();
  await fireEvent.update(screen.getByRole("combobox"), "gg");
  await vi.advanceTimersByTimeAsync(200);
  const ggal = screen.getByRole("button", { name: "Watch GGAL" });
  expect(ggal.getAttribute("aria-pressed")).toBe("true");
  await fireEvent.mouseDown(ggal);
  expect(api.DELETE).toHaveBeenCalledWith("/api/instruments/watch/{watched_id}", {
    params: { path: { watched_id: 3 } },
  });
  await fireEvent.mouseDown(screen.getByRole("button", { name: "Watch GGALD" }));
  expect(api.POST).toHaveBeenCalledWith("/api/instruments/watch", {
    body: { symbol: "GGALD", market: "byma", note: "" },
  });
  expect(router.currentRoute.value.fullPath).toBe("/");
});

it("emits the pick instead of opening the ticker when navigation is off", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/", component: { template: "<div />" } }],
  });
  await router.push("/");
  const { emitted } = render(TickerSearch, {
    props: { navigate: false, placeholder: "Add a ticker" },
    global: { plugins: [router] },
  });
  const input = screen.getByPlaceholderText("Add a ticker");
  await fireEvent.update(input, "gg");
  await vi.advanceTimersByTimeAsync(200);
  await fireEvent.keyDown(input, { key: "Enter" });
  expect(emitted().pick?.[0]).toEqual([result("GGAL")]);
  expect(router.currentRoute.value.fullPath).toBe("/");
});
