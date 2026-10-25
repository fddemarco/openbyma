import type { Config, TopLevelSpec } from "vega-lite";
import { SERIES_COLORS } from "@/lib/indicators";
import { SHADES } from "@/lib/calendar";

/** Shared Vega-Lite theme: the validated categorical palette and the app's slate ink. */
export const VEGA_CONFIG: Config = {
  background: "#ffffff",
  font: "ui-sans-serif, system-ui, sans-serif",
  view: { stroke: null },
  range: {
    category: SERIES_COLORS,
    ramp: SHADES.slice(1).map((shade) => shade.bg),
  },
  axis: {
    labelColor: "#475569",
    titleColor: "#334155",
    domainColor: "#e2e8f0",
    gridColor: "#f1f5f9",
    tickColor: "#e2e8f0",
    labelFontSize: 11,
    titleFontSize: 11,
  },
  legend: { labelColor: "#334155", titleColor: "#334155", labelFontSize: 11, orient: "top" },
  line: { strokeWidth: 2 },
  bar: { cornerRadiusEnd: 4 },
};

/** A spec with the shared theme, responsive width and a fixed height. */
export function themed(spec: TopLevelSpec, height = 240): TopLevelSpec {
  return {
    width: "container",
    height,
    ...spec,
    config: { ...VEGA_CONFIG, ...(spec.config ?? {}) },
  } as TopLevelSpec;
}
