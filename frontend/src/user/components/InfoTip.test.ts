import { fireEvent, render, screen } from "@testing-library/vue";
import { expect, it } from "vitest";
import InfoTip from "@/user/components/InfoTip.vue";
import type { IndicatorInfo } from "@/user/api/client";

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

it("shows the term as a link that opens the explanation on click", async () => {
  render(InfoTip, { props: { info: rsi } });
  const term = screen.getByRole("button", { name: "RSI 14" });
  expect(term.getAttribute("aria-haspopup")).toBe("dialog");
  expect(screen.queryByRole("dialog")).toBeNull();

  await fireEvent.click(term);

  const dialog = screen.getByRole("dialog", { name: /RSI 14/ });
  expect(dialog.textContent).toContain("Momentum \u00b7 Bounded oscillator");
  expect(dialog.textContent).toContain("The share of recent movement that was up.");
  expect(dialog.textContent).toContain("Above 70 overbought.");
  expect(term.getAttribute("aria-expanded")).toBe("true");
});

it("only hints on hover", async () => {
  const { container } = render(InfoTip, { props: { info: rsi } });
  await fireEvent.mouseEnter(container.firstElementChild as Element);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("Click for details")).toBeTruthy();
});

it("closes with escape, the close button or a backdrop click", async () => {
  render(InfoTip, { props: { info: rsi } });
  const term = screen.getByRole("button", { name: "RSI 14" });

  await fireEvent.click(term);
  await fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();

  await fireEvent.click(term);
  await fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();

  await fireEvent.click(term);
  await fireEvent.click(screen.getByRole("dialog").parentElement as Element);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("shows custom term text from the slot", () => {
  render(InfoTip, { props: { info: rsi }, slots: { default: "Relative strength" } });
  expect(screen.getByRole("button", { name: "Relative strength" })).toBeTruthy();
});
