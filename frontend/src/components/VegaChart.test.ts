import { render, screen } from "@testing-library/vue";
import { expect, it, vi } from "vitest";
import VegaChart from "@/components/VegaChart.vue";

it("renders a Vega-Lite spec as SVG marks", async () => {
  const { container } = render(VegaChart, {
    props: {
      label: "Weights by ticker",
      spec: {
        data: {
          values: [
            { symbol: "GGAL", weight: 0.6 },
            { symbol: "YPFD", weight: 0.4 },
          ],
        },
        mark: "bar",
        encoding: {
          x: { field: "weight", type: "quantitative" },
          y: { field: "symbol", type: "nominal" },
        },
      },
    },
  });
  // One SVG path per bar inside the bar mark group.
  await vi.waitFor(() =>
    expect(container.querySelectorAll(".mark-rect.role-mark path").length).toBe(2),
  );
  expect(screen.getByRole("figure", { name: "Weights by ticker" })).toBeTruthy();
});

it("shows an error instead of throwing on an invalid spec", async () => {
  const { findByText } = render(VegaChart, {
    props: { label: "broken", spec: { data: { values: [] }, mark: "nope" } as never },
  });
  expect(await findByText(/Chart failed/)).toBeTruthy();
});
