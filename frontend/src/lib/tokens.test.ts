import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

// Components style with the semantic tokens from style.css (text-ink-2, bg-surface, text-gain...),
// so light and dark mode and the identity stay in one place. Tailwind's raw palette bypasses them.
const RAW_PALETTE =
  /(?<![\w-])(?:[a-z]+:)*(?:text|bg|border|ring|outline|divide|decoration|fill|stroke|from|to|via|accent|caret|placeholder)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b|(?<![\w-])(?:bg|text)-(?:white|black)\b/g;

const SOURCE = join(__dirname, "..");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "api" ? [] : sources(path);
    return /\.(vue|ts)$/.test(name) && !name.endsWith(".test.ts") ? [path] : [];
  });
}

it("uses design tokens instead of Tailwind palette colors", () => {
  const offenders = sources(SOURCE).flatMap((path) =>
    [...readFileSync(path, "utf8").matchAll(RAW_PALETTE)].map(
      (match) => `${relative(SOURCE, path)}: ${match[0]}`,
    ),
  );
  expect(offenders).toEqual([]);
});
