import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import AddAlert from "@/user/components/AddAlert.vue";
import { api } from "@/user/api/client";
import { ALERT_OPTIONS, alertRule } from "@/user/test/instrumentData";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn() },
}));

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.POST).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/alerts/options") return { data: ALERT_OPTIONS };
    return { data: [] };
  }) as never);
  vi.mocked(api.POST).mockResolvedValue({ data: alertRule() } as never);
});

function renderButton(props: { origin: string } & Record<string, unknown>) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  return render(AddAlert, { props, global: { plugins: [router] } });
}

it("adds a preset in one click", async () => {
  const { emitted } = renderButton({ symbol: "GGAL", origin: "ticker" });
  await fireEvent.click(screen.getByRole("button", { name: "Add alert" }));
  await screen.findByText("Day fall of 5%");
  await fireEvent.click(screen.getAllByRole("button", { name: "Add" })[0]!);
  expect(api.POST).toHaveBeenCalledWith("/api/alerts/rules", {
    body: expect.objectContaining({ condition: "move_down", value: 0.05, symbol: "GGAL" }),
  });
  expect(emitted().added).toHaveLength(1);
  expect(await screen.findByRole("button", { name: "Added" })).toBeTruthy();
});

it("prefills a price rule with the close", async () => {
  renderButton({ symbol: "GGAL", origin: "ticker", price: 7512.345 });
  await fireEvent.click(screen.getByRole("button", { name: "Add alert" }));
  await screen.findByLabelText("When");
  expect((screen.getByLabelText(/Value/) as HTMLInputElement).value).toBe("7512.35");
  await fireEvent.update(screen.getByLabelText(/Value/), "8000");
  await fireEvent.click(screen.getAllByRole("button", { name: "Add" }).at(-1)!);
  expect(api.POST).toHaveBeenCalledWith("/api/alerts/rules", {
    body: expect.objectContaining({ condition: "price_above", value: 8000 }),
  });
});

it("offers only the live check for a strategy", async () => {
  renderButton({ strategyKey: "mine", strategyName: "My momentum", origin: "strategy" });
  await fireEvent.click(screen.getByRole("button", { name: "Add alert" }));
  expect(await screen.findByText("Alert on My momentum")).toBeTruthy();
  expect(screen.queryByText("Day fall of 5%")).toBeNull();
  const select = (await screen.findByLabelText("When")) as HTMLSelectElement;
  expect([...select.options].map((option) => option.value)).toEqual(["strategy_failed"]);
});
