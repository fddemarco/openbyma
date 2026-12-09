import type { Config, TopLevelSpec } from "vega-lite";
import { chartPalette, type ThemeName } from "@/lib/theme";

/** Shared Vega-Lite theme for a mode: the validated categorical palette, the blue ramp and the app's ink. */
export function vegaConfig(theme?: ThemeName): Config {
  const palette = chartPalette(theme);
  return {
    background: palette.surface,
    font: '"Inter Variable", "Inter", ui-sans-serif, system-ui, sans-serif',
    view: { stroke: null },
    range: {
      category: [...palette.series],
      ramp: [...palette.ramp],
    },
    axis: {
      labelColor: palette.text,
      titleColor: palette.textStrong,
      domainColor: palette.border,
      gridColor: palette.grid,
      tickColor: palette.border,
      labelFontSize: 11,
      titleFontSize: 11,
    },
    legend: {
      labelColor: palette.textStrong,
      titleColor: palette.textStrong,
      labelFontSize: 11,
      orient: "top",
    },
    title: { color: palette.textStrong },
    line: { strokeWidth: 2 },
    bar: { cornerRadiusEnd: 4 },
  };
}

/** The light theme, for callers that need a fixed config. */
export const VEGA_CONFIG: Config = vegaConfig("light");

/** A spec with the active mode's theme, responsive width and a fixed height. */
export function themed(spec: TopLevelSpec, height = 240, theme?: ThemeName): TopLevelSpec {
  return {
    width: "container",
    height,
    ...spec,
    config: { ...vegaConfig(theme), ...(spec.config ?? {}) },
  } as TopLevelSpec;
}
