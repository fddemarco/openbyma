import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";

// The admin UI (src/admin) and the user UI (src/user) are separate builds: neither imports
// the other's pages, components or API client, and the shared code imports neither.
const SOURCE = __dirname;

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(ts|vue)$/.test(name) && !name.endsWith(".d.ts") ? [path] : [];
  });
}

function importsOf(path: string): string[] {
  const text = readFileSync(path, "utf8");
  return [...text.matchAll(/(?:from|import\(|vi\.mock\()\s*"([^"]+)"/g)].map((m) => m[1] ?? "");
}

function offending(files: string[], banned: RegExp): string[] {
  return files.flatMap((file) =>
    importsOf(file)
      .filter((spec) => banned.test(spec))
      .map((spec) => `${relative(SOURCE, file)} -> ${spec}`),
  );
}

const ADMIN = /^@\/admin\/|^\.\.\/(\.\.\/)*admin\//;
const USER = /^@\/user\/|^\.\.\/(\.\.\/)*user\//;

it("keeps the admin UI out of the user UI", () => {
  expect(offending(sources(join(SOURCE, "user")), ADMIN)).toEqual([]);
});

it("keeps the user UI out of the admin UI", () => {
  expect(offending(sources(join(SOURCE, "admin")), USER)).toEqual([]);
});

it("keeps both apps out of the shared code", () => {
  const shared = ["components", "lib"].flatMap((dir) => sources(join(SOURCE, dir)));
  expect(offending(shared, ADMIN)).toEqual([]);
  expect(offending(shared, USER)).toEqual([]);
});
