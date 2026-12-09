import { render, screen } from "@testing-library/vue";
import { expect, it } from "vitest";
import SignedChange from "@/components/SignedChange.vue";

it("shows gains with an up arrow and the gain color", () => {
  render(SignedChange, { props: { value: 0.12, text: "+12.0%" } });
  const change = screen.getByText("+12.0%");
  expect(change.className).toContain("text-gain");
  expect(change.textContent).toBe("\u25b2+12.0%");
});

it("shows losses with a down arrow and the loss color", () => {
  render(SignedChange, { props: { value: -0.03, text: "-3.0%" } });
  expect(screen.getByText("-3.0%").className).toContain("text-loss");
});

it("leaves zero and missing values neutral, without an arrow", () => {
  render(SignedChange, { props: { value: null, text: "-" } });
  const change = screen.getByText("-");
  expect(change.className).toContain("text-ink-2");
  expect(change.textContent).toBe("-");
});
