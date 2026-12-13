import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import { review } from "@/user/test/portfolioData";
import HoldingsView from "@/user/views/HoldingsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

const POLICY = {
  sleeves: [
    { key: "cedears", label: "CEDEARs", target: 0.5 },
    { key: "cash", label: "Cash", target: 0.5 },
  ],
  band: 0.05,
  usd_target: null,
  position_cap: 0.05,
  sector_cap: 0.25,
  core: ["SPY"],
  benchmark: "SPY",
  review_months: [6, 12],
  max_trades_per_month: 4,
  trade_cost_rate: 0.006,
  max_monthly_cost: 0.002,
  planned_buys: [],
  fallback_ccl: null,
};

beforeEach(() => {
  for (const method of ["GET", "POST", "PUT", "DELETE"] as const)
    vi.mocked(api[method]).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/holdings/policy") return { data: structuredClone(POLICY) };
    if (path === "/api/holdings/review") return { data: review() };
    return { data: [] };
  }) as never);
  vi.mocked(api.POST).mockResolvedValue({ data: {} } as never);
  vi.mocked(api.PUT).mockResolvedValue({ data: POLICY } as never);
});

async function renderView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(HoldingsView, { global: { plugins: [router] } });
}

it("shows drift, caps and the review calendar", async () => {
  await renderView();
  expect(await screen.findByText("+30.0 pp")).toBeTruthy();
  expect(screen.getAllByText("outside the band")).toHaveLength(2);
  expect(screen.getByText(/above the 5.0% cap/)).toBeTruthy();
  expect(screen.getByText(/Next review 2027-06-01/)).toBeTruthy();
});

it("adds a holding", async () => {
  await renderView();
  await fireEvent.update(await screen.findByLabelText("Ticker"), "ggal");
  await fireEvent.update(screen.getByLabelText("Quantity"), "10");
  await fireEvent.click(screen.getByRole("button", { name: "Add holding" }));
  await vi.waitFor(() =>
    expect(vi.mocked(api.POST)).toHaveBeenCalledWith("/api/holdings", {
      body: expect.objectContaining({ symbol: "ggal", quantity: 10, sleeve: "cedears" }),
    }),
  );
});

it("warns when the targets don't add up and saves the policy", async () => {
  await renderView();
  await fireEvent.click(await screen.findByRole("tab", { name: "Target mix and policy" }));
  const target = screen.getByLabelText("Target of sleeve 1");
  await fireEvent.update(target, "40");
  await fireEvent.change(target);
  expect(screen.getByTestId("targets-total").textContent).toContain("must add up to 100%");
  await fireEvent.click(screen.getByRole("button", { name: "Save policy" }));
  await vi.waitFor(() => expect(vi.mocked(api.PUT)).toHaveBeenCalled());
});
