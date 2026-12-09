import { readonly, ref } from "vue";

/**
 * Light and dark mode, and the colors that canvas and SVG charts need as literal values
 * (CSS utilities use the tokens in style.css instead). docs/visual-identity.md has the rationale.
 */

export type ThemeName = "light" | "dark";
export type ThemePreference = ThemeName | "system";

export const THEME_STORAGE_KEY = "openbyma-theme";
const PREFERENCES: readonly ThemePreference[] = ["system", "light", "dark"];

/**
 * Categorical series hues, in their fixed slot order. Both modes are the dataviz skill's
 * validated sets (adjacent CVD separation and lightness band), the dark one against the dark surface.
 */
export const SERIES_LIGHT = [
  "#2a78d6",
  "#eb6834",
  "#1baf7a",
  "#eda100",
  "#e87ba4",
  "#008300",
  "#6250d6",
  "#e34948",
] as const;
export const SERIES_DARK = [
  "#338ced",
  "#e76624",
  "#00a888",
  "#d28e05",
  "#e24d8b",
  "#0aac23",
  "#9887ef",
  "#eb6263",
] as const;

export interface ChartPalette {
  surface: string;
  text: string;
  textStrong: string;
  grid: string;
  border: string;
  /** Benchmarks and other reference series that should sit behind the strategy lines. */
  muted: string;
  /** Dotted reference lines (overbought/oversold levels, zero). */
  reference: string;
  /** Shading for a period the data only partly covers. */
  partial: string;
  /** Gain and loss marks: candles, histogram bars, markers. Validated as a CVD-safe pair. */
  up: string;
  down: string;
  series: readonly string[];
  /** One-hue magnitude ramp, lowest to highest, for Vega-Lite's `ramp` range. */
  ramp: readonly string[];
}

export const CHART_PALETTES: Record<ThemeName, ChartPalette> = {
  light: {
    surface: "#ffffff",
    text: "#4b5b70",
    textStrong: "#14233a",
    grid: "#edf1f5",
    border: "#d5dde6",
    muted: "#5a697e",
    reference: "#8a98aa",
    partial: "rgba(125, 140, 160, 0.18)",
    up: "#1a8a6a",
    down: "#d1492f",
    series: SERIES_LIGHT,
    ramp: ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"],
  },
  dark: {
    surface: "#111a26",
    text: "#a3b1c2",
    textStrong: "#e6edf5",
    grid: "#1b2738",
    border: "#24324a",
    muted: "#8796a8",
    reference: "#5d6f88",
    partial: "rgba(135, 150, 168, 0.16)",
    up: "#22a884",
    down: "#ef6447",
    series: SERIES_DARK,
    ramp: ["#1757ac", "#2370cd", "#519ced", "#9dc8f7"],
  },
};

const preference = ref<ThemePreference>("system");
const active = ref<ThemeName>("light");

/** The user's choice: system, light or dark. */
export const themePreference = readonly(preference);
/** The mode on screen now. Charts watch it to repaint. */
export const activeTheme = readonly(active);

export function resolveTheme(choice: ThemePreference, systemPrefersDark: boolean): ThemeName {
  if (choice === "system") return systemPrefersDark ? "dark" : "light";
  return choice;
}

export function parsePreference(value: string | null): ThemePreference {
  return PREFERENCES.find((option) => option === value) ?? "system";
}

/** The next choice in the header toggle's cycle: system, light, dark. */
export function nextPreference(choice: ThemePreference): ThemePreference {
  return PREFERENCES[(PREFERENCES.indexOf(choice) + 1) % PREFERENCES.length] ?? "system";
}

function systemPrefersDark(): boolean {
  return typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)").matches
    : false;
}

function apply(): void {
  active.value = resolveTheme(preference.value, systemPrefersDark());
  document.documentElement.dataset.theme = active.value;
}

/** Read the saved choice, apply it and follow OS changes while the choice is "system". */
export function initTheme(): void {
  preference.value = parsePreference(window.localStorage.getItem(THEME_STORAGE_KEY));
  apply();
  if (typeof window.matchMedia === "function") {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", apply);
  }
}

export function setThemePreference(choice: ThemePreference): void {
  preference.value = choice;
  if (choice === "system") window.localStorage.removeItem(THEME_STORAGE_KEY);
  else window.localStorage.setItem(THEME_STORAGE_KEY, choice);
  apply();
}

export function chartPalette(theme: ThemeName = active.value): ChartPalette {
  return CHART_PALETTES[theme];
}

/**
 * The given light-mode color in the active mode. Series colors are stored as their light hex
 * (libraries assign them by slot); this swaps a slot hue or a gain/loss mark for its dark step.
 */
export function themedColor(color: string, theme: ThemeName = active.value): string {
  if (theme === "light") return color;
  const light = CHART_PALETTES.light;
  const dark = CHART_PALETTES.dark;
  const slot = SERIES_LIGHT.findIndex((hex) => hex === color.toLowerCase());
  if (slot >= 0) return SERIES_DARK[slot] ?? color;
  const roles = ["up", "down", "muted", "reference", "text", "textStrong"] as const;
  const role = roles.find((key) => light[key] === color.toLowerCase());
  return role ? dark[role] : color;
}

/** lightweight-charts options shared by every chart: surface, text, grid and scale borders. */
export function chartChrome(theme: ThemeName = active.value) {
  const palette = chartPalette(theme);
  return {
    layout: {
      background: { color: palette.surface },
      textColor: palette.text,
      fontSize: 11,
      fontFamily: '"Inter Variable", "Inter", ui-sans-serif, system-ui, sans-serif',
      panes: { separatorColor: palette.border, separatorHoverColor: palette.grid },
    },
    grid: { vertLines: { color: palette.grid }, horzLines: { color: palette.grid } },
    timeScale: { borderColor: palette.border },
    rightPriceScale: { borderColor: palette.border },
    leftPriceScale: { borderColor: palette.border },
  };
}
