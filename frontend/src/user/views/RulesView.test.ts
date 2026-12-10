import { render, screen } from "@testing-library/vue";
import { expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { api } from "@/user/api/client";
import RulesView from "@/user/views/RulesView.vue";

vi.mock("@/user/api/client", async (original) => ({
  ...(await original<typeof import("@/user/api/client")>()),
  api: { GET: vi.fn() },
}));

it("groups the rules by summary section, with anchors", async () => {
  Element.prototype.scrollIntoView = vi.fn();
  vi.mocked(api.GET).mockResolvedValue({
    data: [
      {
        key: "allocation-drift",
        name: "Allocation drift",
        section: "allocation",
        trigger: "A sleeve is 5 points off.",
        logic: "Weight - target.",
        evidence: "Vanguard.",
        strength: "Moderate",
        references: ["Vanguard (2010)"],
        settings: ["Holdings page"],
      },
    ],
  } as never);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:any(.*)", component: RulesView }],
  });
  await router.push("/rules#allocation");
  const { container } = render({ template: "<RouterView />" }, { global: { plugins: [router] } });
  expect(await screen.findByText("Allocation drift")).toBeTruthy();
  expect(container.querySelector("#allocation #allocation-drift")).not.toBeNull();
  expect(screen.getByText("Weight - target.")).toBeTruthy();
});
