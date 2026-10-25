import { fireEvent, render, screen } from "@testing-library/vue";
import { expect, it } from "vitest";
import InfoTip from "@/components/InfoTip.vue";
import type { IndicatorInfo } from "@/lib/api/client";

const rsi: IndicatorInfo = {
  column: "rsi_14",
  label: "RSI 14",
  family: "momentum",
  kind: "bounded_oscillator",
  pane: "separate",
  params: "14",
  definition: "The share of recent movement that was up.",
  interpretation: "Above 70 overbought.",
  group: null,
  reference_lines: [30, 70],
  percent: false,
};

it("shows the classification, definition and interpretation on demand", async () => {
  render(InfoTip, { props: { info: rsi } });
  expect(screen.queryByRole("tooltip")).toBeNull();

  await fireEvent.click(screen.getByRole("button", { name: "About RSI 14" }));

  const tooltip = screen.getByRole("tooltip");
  expect(tooltip.textContent).toContain("Momentum · Bounded oscillator");
  expect(tooltip.textContent).toContain("The share of recent movement that was up.");
  expect(tooltip.textContent).toContain("Above 70 overbought.");
});

it("opens on hover and closes with escape", async () => {
  const { container } = render(InfoTip, { props: { info: rsi } });
  await fireEvent.mouseEnter(container.firstElementChild as Element);
  expect(screen.getByRole("tooltip")).toBeTruthy();

  await fireEvent.mouseLeave(container.firstElementChild as Element);
  expect(screen.queryByRole("tooltip")).toBeNull();

  const button = screen.getByRole("button");
  await fireEvent.click(button);
  await fireEvent.keyDown(button, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).toBeNull();
});
