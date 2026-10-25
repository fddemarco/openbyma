import { fireEvent, render, screen } from "@testing-library/vue";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import TickerSearch from "@/components/TickerSearch.vue";
import { api, type SearchResult } from "@/lib/api/client";

vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api: { GET: vi.fn() },
}));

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
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockResolvedValue({ data: [result("GGAL"), result("GGALD", false)] } as never);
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
  expect(api.GET).not.toHaveBeenCalled();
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
  expect(api.GET).not.toHaveBeenCalled();
});
