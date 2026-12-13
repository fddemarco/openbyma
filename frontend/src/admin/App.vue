<script setup lang="ts">
import BrandWordmark from "@/components/BrandWordmark.vue";
import ThemeToggle from "@/components/ThemeToggle.vue";
import { routes } from "@/admin/router";

const nav = routes.filter((r) => r.meta);
</script>

<template>
  <div class="min-h-screen">
    <a
      href="#main"
      class="sr-only rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50"
      >Skip to content</a
    >
    <header class="border-b border-line bg-surface">
      <div class="mx-auto flex max-w-6xl items-center gap-6 px-4 pt-3 pb-2">
        <RouterLink to="/" class="rounded-sm" aria-label="OpenBYMA admin home">
          <BrandWordmark :size="19" />
        </RouterLink>
        <div class="ml-auto flex items-center gap-2">
          <span class="rounded-full border border-line px-2 py-0.5 text-xs text-ink-2">Admin</span>
          <ThemeToggle />
        </div>
      </div>
      <nav class="mx-auto flex max-w-6xl gap-5 px-4 text-sm" aria-label="Main">
        <RouterLink
          v-for="r in nav"
          :key="r.path"
          :to="r.path"
          class="border-b-2 border-transparent py-2 text-ink-2 hover:text-ink"
          active-class="border-accent! font-semibold text-ink!"
        >
          {{ r.meta?.title }}
        </RouterLink>
      </nav>
    </header>
    <main id="main" class="mx-auto max-w-6xl px-4 py-6">
      <RouterView />
    </main>
  </div>
</template>
