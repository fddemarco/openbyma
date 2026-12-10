/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig, type Plugin } from "vite";

// Two apps, built and served separately: `--mode admin` (src/admin, the admin API) and
// `--mode user` (src/user, the user API). Neither bundle contains the other's pages.
const APPS = {
  admin: { port: process.env.API_PORT ?? 8000 },
  user: { port: process.env.USER_API_PORT ?? 8001 },
} as const;
type AppName = keyof typeof APPS;

function appFor(mode: string): AppName {
  return mode === "admin" ? "admin" : "user";
}

/** index.html loads the chosen app's entry point. */
function entry(app: AppName): Plugin {
  return {
    name: "openbyma-entry",
    transformIndexHtml: {
      order: "pre",
      handler: (html) => html.replace("/src/main.ts", `/src/${app}/main.ts`),
    },
  };
}

export default defineConfig(({ mode }) => {
  const app = appFor(mode);
  return {
    plugins: [vue(), tailwindcss(), entry(app)],
    resolve: {
      alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
    },
    build: { outDir: `dist/${app}`, emptyOutDir: true },
    server: {
      proxy: { "/api": `http://localhost:${APPS[app].port}` },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["src/test/setup.ts"],
      coverage: {
        provider: "v8",
        include: ["src/**/*.{ts,vue}"],
        exclude: ["src/test/**", "src/**/*.test.ts", "src/*/api/schema.d.ts"],
        reporter: ["text-summary", "json-summary", "lcov"],
      },
    },
  };
});
