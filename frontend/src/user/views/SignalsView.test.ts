import { fireEvent, render, screen, within } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api, type SignalBreakdown, type SignalCount } from "@/user/api/client";
import { signalVote } from "@/user/test/signalData";
import SignalsView from "@/user/views/SignalsView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn() },
}));

function count(symbol: string, positive: number, neutral: number, negative: number): SignalCount {
  return {
    symbol,
    settlement: "24HS",
    currency: "ARS",
    panel: "leading-equity",
    trade_date: "2026-12-04",
    close: 100,
    daily_return: 0.01,
    positive,
    neutral,
    negative,
    horizons: [
      { horizon: 20, positive, neutral: 0, negative: 0 },
      { horizon: 50, positive: 0, neutral, negative },
    ],
  };
}

const rows = [count("GGAL", 5, 2, 1), count("YPFD", 1, 3, 4)];
const detail: SignalBreakdown = {
  ...count("GGAL", 1, 1, 0),
  horizons: [
    { horizon: 20, positive: 1, neutral: 0, negative: 0 },
    { horizon: 50, positive: 0, neutral: 1, negative: 0 },
  ],
  votes: [
    signalVote("close_vs_ema_12", 1, 1, true),
    signalVote("close_vs_kama_10", 1, 1),
    signalVote("close_vs_psar", 1, -1),
    signalVote("rsi_14", 2, 0, true, 50, "momentum"),
  ],
};

beforeEach(() => {
  vi.mocked(api.GET).mockImplementation((async (path: string) =>
    path === "/api/signals" ? { data: rows } : { data: detail }) as never);
});

async function renderView(query = "") {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/signals", component: SignalsView },
      { path: "/indicators/:symbol", component: { template: "<div />" } },
    ],
  });
  await router.push(`/signals${query}`);
  render(SignalsView, { global: { plugins: [router] } });
  return router;
}

it("shows only the counts by default", async () => {
  await renderView();
  await screen.findByText("GGAL");
  const ggal = screen.getAllByRole("row")[1]!;
  expect(within(ggal).getByLabelText("20 bars: 5 positive, 0 neutral, 0 negative")).toBeTruthy();
  expect(screen.getByRole("columnheader", { name: "50 bars" })).toBeTruthy();
  expect(within(ggal).getByRole("img").getAttribute("aria-label")).toBe(
    "5 positive, 2 neutral, 1 negative",
  );
  expect(within(ggal).getByText("+4")).toBeTruthy();
  expect(screen.queryByText("Counted indicator")).toBeNull();
});

it("switches the method and keeps it in the URL", async () => {
  const router = await renderView();
  await screen.findByText("GGAL");
  await fireEvent.click(screen.getByRole("button", { name: "Statistical" }));
  await vi.waitFor(() => expect(router.currentRoute.value.query.method).toBe("statistical"));
  await vi.waitFor(() =>
    expect(api.GET).toHaveBeenCalledWith("/api/signals", {
      params: { query: { method: "statistical" } },
    }),
  );
});

it("drills down to the counted indicators, then to their look-alikes", async () => {
  const router = await renderView();
  await fireEvent.click(await screen.findByText("YPFD"));
  await vi.waitFor(() => expect(router.currentRoute.value.query.symbol).toBe("YPFD"));
  await screen.findByText("Counted indicator");

  expect(screen.getByText("CLOSE_VS_EMA_12")).toBeTruthy();
  const headings = screen.getAllByRole("columnheader").map((cell) => cell.textContent ?? "");
  expect(headings.some((text) => text.startsWith("20 bars (about 4 weeks)"))).toBe(true);
  expect(headings.some((text) => text.startsWith("50 bars"))).toBe(true);
  expect(screen.getByText("Momentum")).toBeTruthy();
  expect(screen.queryByText("CLOSE_VS_PSAR")).toBeNull();
  const toggle = screen.getByRole("button", { name: /1 of 2 agree/ });
  await fireEvent.click(toggle);
  expect(screen.getByText("CLOSE_VS_PSAR")).toBeTruthy();
  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByRole("link", { name: /All 4 indicators/ }).getAttribute("href")).toBe(
    "/indicators/GGAL?settlement=24HS",
  );
});
