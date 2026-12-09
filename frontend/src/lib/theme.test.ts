import { afterEach, describe, expect, it } from "vitest";
import {
  CHART_PALETTES,
  SERIES_DARK,
  SERIES_LIGHT,
  THEME_STORAGE_KEY,
  activeTheme,
  nextPreference,
  parsePreference,
  resolveTheme,
  setThemePreference,
  themePreference,
  themedColor,
} from "@/lib/theme";

afterEach(() => {
  setThemePreference("system");
});

describe("resolveTheme", () => {
  it("follows the OS only when the choice is system", () => {
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });
});

describe("preferences", () => {
  it("parses saved values and falls back to system", () => {
    expect(parsePreference("dark")).toBe("dark");
    expect(parsePreference("sepia")).toBe("system");
    expect(parsePreference(null)).toBe("system");
  });

  it("cycles system, light, dark", () => {
    expect(nextPreference("system")).toBe("light");
    expect(nextPreference("light")).toBe("dark");
    expect(nextPreference("dark")).toBe("system");
  });

  it("saves an explicit choice, marks <html> and forgets it on system", () => {
    setThemePreference("dark");
    expect(themePreference.value).toBe("dark");
    expect(activeTheme.value).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    setThemePreference("system");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
  });
});

describe("themedColor", () => {
  it("keeps light colors in light mode", () => {
    expect(themedColor(SERIES_LIGHT[2], "light")).toBe(SERIES_LIGHT[2]);
  });

  it("swaps a series slot for the same slot's dark step", () => {
    SERIES_LIGHT.forEach((color, slot) => {
      expect(themedColor(color, "dark")).toBe(SERIES_DARK[slot]);
    });
  });

  it("swaps gain/loss marks and leaves unknown colors alone", () => {
    expect(themedColor(CHART_PALETTES.light.up, "dark")).toBe(CHART_PALETTES.dark.up);
    expect(themedColor(CHART_PALETTES.light.down, "dark")).toBe(CHART_PALETTES.dark.down);
    expect(themedColor("#123456", "dark")).toBe("#123456");
  });
});
