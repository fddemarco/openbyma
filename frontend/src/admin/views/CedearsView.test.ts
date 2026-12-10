import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api, type CedearMapping } from "@/admin/api/client";
import CedearsView from "@/admin/views/CedearsView.vue";

vi.mock("@/admin/api/client", async (original) => ({
  ...(await original<typeof import("@/admin/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

function mapping(symbol: string, ratio: number | null, estimated = false): CedearMapping {
  return {
    byma_symbol: symbol,
    us_symbol: symbol,
    ratio,
    ratio_estimated: estimated,
    name: `${symbol} Inc`,
    exchange: "NASDAQ",
    origin: "auto",
    updated_at: "2026-12-05T12:00:00",
  };
}

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockResolvedValue({
    data: [mapping("AAPL", 20), mapping("KO", 5, true), mapping("NEW", null)],
  } as never);
  vi.mocked(api.PUT).mockReset();
  vi.mocked(api.PUT).mockResolvedValue({ data: mapping("KO", 5) } as never);
  vi.mocked(api.POST).mockReset();
  vi.mocked(api.POST).mockResolvedValue({
    data: { added: ["NEW"], updated: [], kept_manual: ["AAPL"], not_on_yahoo: ["NEW"] },
  } as never);
});

async function renderView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/cedears", component: CedearsView },
      { path: "/:any(.*)", component: { template: "<div />" } },
    ],
  });
  await router.push("/cedears");
  render(CedearsView, { global: { plugins: [router] } });
  await screen.findByRole("link", { name: "AAPL" });
}

it("filters the rows that need attention", async () => {
  await renderView();
  expect(screen.getByText(/2 need attention/)).toBeTruthy();
  await fireEvent.click(screen.getByLabelText("Needs attention only"));
  expect(screen.queryByRole("link", { name: "AAPL" })).toBeNull();
  expect(screen.getByRole("link", { name: "KO" })).toBeTruthy();
});

it("saves an edited ratio as a manual mapping", async () => {
  await renderView();
  await fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[1]!);
  await fireEvent.update(screen.getByLabelText("Ratio"), "10");
  await fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(api.PUT).toHaveBeenCalledWith("/api/cedears/mapping/{byma_symbol}", {
    params: { path: { byma_symbol: "KO" } },
    body: { us_symbol: "KO", ratio: 10, ratio_estimated: false },
  });
});

it("shows the sync report", async () => {
  await renderView();
  await fireEvent.click(screen.getByRole("button", { name: "Sync from BYMA" }));
  expect((await screen.findByTestId("sync-report")).textContent).toContain(
    "Not in the Yahoo universe: NEW",
  );
});
