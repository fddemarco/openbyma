import { fireEvent, render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import DailySchedule from "@/admin/components/DailySchedule.vue";
import { api, type DailySchedule as Schedule } from "@/admin/api/client";

vi.mock("@/admin/api/client", async (original) => ({
  ...(await original<typeof import("@/admin/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn() },
}));

function status(partial: Partial<Schedule> = {}): Schedule {
  return {
    enabled: true,
    run_at: "18:30",
    timezone: "America/Argentina/Buenos_Aires",
    next_run: "2026-12-11T21:30:00Z",
    running: false,
    last: {
      market_date: "2026-12-10",
      started_at: "2026-12-10T21:30:00Z",
      finished_at: "2026-12-10T21:40:00Z",
      success: false,
      steps: [
        { name: "byma-candles", status: "success", detail: "1200 rows", run_id: 4 },
        { name: "dbt build", status: "failed", detail: "1 failed: model.x", run_id: null },
        { name: "indicators", status: "skipped", detail: "An earlier step failed", run_id: null },
      ],
    },
    ...partial,
  };
}

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.POST).mockReset();
});

async function renderIt() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: { template: "<div />" } }],
  });
  render(DailySchedule, { global: { plugins: [router] } });
  return screen.findByTestId("daily-schedule");
}

it("shows the next run and the steps of the last one", async () => {
  vi.mocked(api.GET).mockResolvedValue({ data: status() } as never);
  await renderIt();
  expect(screen.getByTestId("next-run").textContent).toContain("Next: Fri 11 Dec, 18:30");
  const last = screen.getByTestId("last-run");
  expect(last.textContent).toContain("1 failed: model.x");
  expect(last.textContent).toContain("skipped");
});

it("explains how to turn it on, and runs it now", async () => {
  vi.mocked(api.GET).mockResolvedValue({
    data: status({ enabled: false, run_at: null, next_run: null, last: null }),
  } as never);
  vi.mocked(api.POST).mockResolvedValue({ data: status({ running: true }) } as never);
  await renderIt();
  expect(screen.getByText(/Not scheduled/)).toBeTruthy();
  await fireEvent.click(screen.getByRole("button", { name: "Run now" }));
  expect(api.POST).toHaveBeenCalledWith("/api/schedule/run");
});
