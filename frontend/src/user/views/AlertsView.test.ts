import { fireEvent, render, screen, within } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import { ALERT_OPTIONS, alertRule } from "@/user/test/instrumentData";
import AlertsView from "@/user/views/AlertsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

const EVENT = {
  id: 3,
  rule_id: 1,
  rule_name: "GGAL: price at or above 7,000.00",
  condition: "price_above",
  symbol: "GGAL",
  market_date: "2026-12-07",
  observed: 7500,
  message: "GGAL: price at or above 7,000.00 (close 7,500.00).",
  seen: false,
  created_at: "2026-12-08T10:00:00Z",
};

beforeEach(() => {
  for (const method of ["GET", "POST", "PUT", "DELETE"] as const)
    vi.mocked(api[method]).mockReset();
  vi.mocked(api.GET).mockImplementation((async (path: string) => {
    if (path === "/api/alerts/options") return { data: ALERT_OPTIONS };
    if (path === "/api/alerts/rules") return { data: [alertRule()] };
    if (path === "/api/alerts/events") return { data: [EVENT] };
    return { data: [] };
  }) as never);
  vi.mocked(api.POST).mockResolvedValue({
    data: { fired: [EVENT], sent: 1, channels: ["email", "telegram"], rules: 1 },
  } as never);
  vi.mocked(api.PUT).mockResolvedValue({ data: alertRule() } as never);
});

async function renderView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(AlertsView, { global: { plugins: [router] } });
  await screen.findByText(EVENT.message);
}

it("lists fired alerts and the rules", async () => {
  await renderView();
  expect(within(screen.getByTestId("events")).getByText("New")).toBeTruthy();
  const rules = screen.getByTestId("rules");
  expect(within(rules).getByText("7,000.00")).toBeTruthy();
  expect(within(rules).getAllByText("GGAL", { selector: "td" })).toHaveLength(2);
});

it("checks now, sending what fires", async () => {
  await renderView();
  await fireEvent.click(screen.getByLabelText("Send what fires by email and Telegram"));
  await fireEvent.click(screen.getByRole("button", { name: "Check now" }));
  expect(api.POST).toHaveBeenCalledWith("/api/alerts/check", {
    params: { query: { send: true } },
  });
  expect(await screen.findByText(/1 sent by email and Telegram/)).toBeTruthy();
});

it("turns a rule off", async () => {
  await renderView();
  await fireEvent.click(screen.getByLabelText(`Enable ${alertRule().name}`));
  expect(api.PUT).toHaveBeenCalledWith("/api/alerts/rules/{rule_id}", {
    params: { path: { rule_id: 1 } },
    body: expect.objectContaining({ enabled: false }),
  });
});
