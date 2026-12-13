import { render, screen } from "@testing-library/vue";
import { beforeEach, expect, it, vi } from "vitest";
import EquityChart from "@/user/components/EquityChart.vue";
import type { StrategyResult } from "@/user/api/client";

const added: { kind: string; options: Record<string, unknown>; data: unknown[] }[] = [];

vi.mock("lightweight-charts", () => ({
  AreaSeries: "Area",
  LineSeries: "Line",
  CrosshairMode: { Normal: 0 },
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
  createChart: () => ({
    addSeries: (kind: string, options: Record<string, unknown>) => {
      const entry = { kind, options, data: [] as unknown[] };
      added.push(entry);
      return { setData: (data: unknown[]) => (entry.data = data) };
    },
    priceScale: () => ({ applyOptions: vi.fn() }),
    remove: vi.fn(),
    timeScale: () => ({ fitContent: vi.fn() }),
    subscribeCrosshairMove: vi.fn(),
  }),
}));

function strategy(partial: StrategyResult["partial_equity"]): StrategyResult {
  return {
    strategy: "hrp",
    label: "Hierarchical risk parity",
    weights: [],
    metrics: null,
    equity: [
      { trade_date: "2026-10-19", value: 1.0 },
      { trade_date: "2026-10-20", value: 1.01 },
    ],
    partial_equity: partial,
    risk: null,
    error: null,
  };
}

const benchmark = ["2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22"].map((day) => ({
  trade_date: day,
  value: 1,
}));

beforeEach(() => {
  added.length = 0;
});

it("shades the partial window and continues each curve into it", () => {
  render(EquityChart, {
    props: {
      strategies: [
        strategy([
          { trade_date: "2026-10-21", value: 1.02 },
          { trade_date: "2026-10-22", value: 1.03 },
        ]),
      ],
      benchmark,
    },
  });

  const [shade, ...lines] = added;
  expect(shade?.kind).toBe("Area");
  expect(shade?.options.priceScaleId).toBe("partial");
  expect(shade?.data).toEqual([
    { time: "2026-10-21", value: 1 },
    { time: "2026-10-22", value: 1 },
  ]);
  const partial = lines.find((line) => line.options.lineStyle === 1);
  expect(partial?.data).toEqual([
    { time: "2026-10-20", value: 1.01 },
    { time: "2026-10-21", value: 1.02 },
    { time: "2026-10-22", value: 1.03 },
  ]);
  expect(screen.getByText("Partial window")).toBeTruthy();
  expect(screen.getByText(/last 2 trading days \(2026-10-21 \u2192 2026-10-22\)/)).toBeTruthy();
});

it("draws no shade when the windows cover every day", () => {
  render(EquityChart, { props: { strategies: [strategy([])], benchmark } });

  expect(added.map((series) => series.kind)).toEqual(["Line", "Line"]);
  expect(screen.queryByText("Partial window")).toBeNull();
});
