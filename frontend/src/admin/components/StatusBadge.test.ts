import { render, screen } from "@testing-library/vue";
import { expect, it } from "vitest";
import StatusBadge from "./StatusBadge.vue";

it("renders the status with its color", () => {
  render(StatusBadge, { props: { status: "failed" } });
  const badge = screen.getByText("failed");
  expect(badge.className).toContain("bg-danger-soft");
});

it("marks partial runs apart from failed ones", () => {
  render(StatusBadge, { props: { status: "partial" } });
  expect(screen.getByText("partial").className).toContain("bg-warn-soft");
});
