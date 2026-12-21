import { render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api, type Run } from "@/admin/api/client";
import RunsView from "@/admin/views/RunsView.vue";

vi.mock("@/admin/api/client", async (original) => ({
  ...(await original<typeof import("@/admin/api/client")>()),
  api: { GET: vi.fn(), POST: vi.fn() },
}));

function run(id: number, logsUrl: string | null): Run {
  return {
    id,
    pipeline_id: 1,
    status: "success",
    trigger: "app",
    recover_from: null,
    recover_to: null,
    started_at: "2026-12-21T03:35:51",
    finished_at: "2026-12-21T03:40:00",
    rows_loaded: 10,
    error: null,
    warnings: [],
    logs_url: logsUrl,
  };
}

beforeEach(() => {
  vi.mocked(api.GET).mockReset();
  vi.mocked(api.GET).mockImplementation(((path: string) =>
    Promise.resolve({
      data:
        path === "/api/runs"
          ? [run(2, "https://console.cloud.google.com/logs/query;query=x?project=p"), run(1, null)]
          : [],
    })) as never);
});

it("links a run to its logs in Google Cloud when it has them", async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/runs", component: RunsView }],
  });
  await router.push("/runs");
  render(RunsView, { global: { plugins: [router] } });

  const links = await screen.findAllByTestId("run-logs");
  expect(links).toHaveLength(1);
  expect(links[0]?.getAttribute("href")).toBe(
    "https://console.cloud.google.com/logs/query;query=x?project=p",
  );
  expect(links[0]?.getAttribute("target")).toBe("_blank");
});
