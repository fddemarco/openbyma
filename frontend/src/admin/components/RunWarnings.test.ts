import { render, screen } from "@testing-library/vue";
import { expect, it } from "vitest";
import RunWarnings from "./RunWarnings.vue";

it("lists every warning with a count", () => {
  render(RunWarnings, {
    props: { warnings: ["panel etf: all 3 row(s) are zero", "GGAL 24HS D: dropped 1 bar"] },
  });
  expect(screen.getByText("2 warnings")).toBeTruthy();
  expect(screen.getByText("panel etf: all 3 row(s) are zero")).toBeTruthy();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
});

it("uses the singular for one warning", () => {
  render(RunWarnings, { props: { warnings: ["only one"] } });
  expect(screen.getByText("1 warning")).toBeTruthy();
});
