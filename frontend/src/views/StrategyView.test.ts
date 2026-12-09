import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/lib/api/client";
import { backtest, detail } from "@/test/portfolioData";
import StrategyView from "@/views/StrategyView.vue";

vi.mock("lightweight-charts", () => ({
  createChart: vi.fn(() => ({
    addSeries: vi.fn(() => ({ setData: vi.fn() })),
    timeScale: () => ({ fitContent: vi.fn() }),
    remove: vi.fn(),
  })),
  LineSeries: "LineSeries",
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
}));

vi.mock("@/lib/api/client", async (original) => ({
  ...(await original<typeof import("@/lib/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

async function open(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/strategies/:key", component: StrategyView },
      { path: "/:any(.*)", component: { template: "<div />" } },
    ],
  });
  await router.push(path);
  render({ template: "<RouterView />" }, { global: { plugins: [router] } });
  return router;
}

beforeEach(() => {
  for (const method of ["GET", "POST", "PUT", "DELETE"] as const)
    vi.mocked(api[method]).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) =>
    path === "/api/strategies/{key}"
      ? { data: detail("buy-and-hold", "Buy and hold") }
      : { data: backtest("buy-and-hold", "Buy and hold") }) as never);
  vi.mocked(api.POST).mockResolvedValue({ data: backtest("draft", "Draft", false) } as never);
});

it("explains a predefined strategy and shows its backtest", async () => {
  await open("/strategies/buy-and-hold");
  expect(await screen.findByText("Never rebalance.")).toBeTruthy();
  expect(screen.getByText("Some evidence")).toBeTruthy();
  expect(screen.getByText("A paper (2020)")).toBeTruthy();
  expect((await screen.findAllByText("+12.0%")).length).toBe(2);
  const duplicate = screen.getByRole("link", { name: "Duplicate and edit" });
  expect(duplicate.getAttribute("href")).toBe("/strategies/new?from=buy-and-hold");
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
});

it("duplicates a strategy into an editor with a live preview", async () => {
  await open("/strategies/new?from=buy-and-hold");
  const name = (await screen.findByLabelText("Name")) as HTMLInputElement;
  expect(name.value).toBe("Buy and hold (my version)");
  await fireEvent.update(name, "Sixty forty");
  expect((screen.getByLabelText("Key") as HTMLInputElement).value).toBe("sixty-forty");
  await vi.waitFor(() =>
    expect(vi.mocked(api.POST)).toHaveBeenCalledWith("/api/strategies/preview", expect.anything()),
  );
  expect(
    await screen.findByText("No result: No holdings with a dollar price history."),
  ).toBeTruthy();
});
