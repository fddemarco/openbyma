<script setup lang="ts">
import TickerSearch from "@/components/TickerSearch.vue";
import { routes } from "@/router";

const nav = routes.filter((r) => r.meta);
</script>

<template>
  <div class="min-h-screen">
    <header class="border-b border-slate-200 bg-white">
      <div class="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <span class="font-semibold">OpenBYMA</span>
        <nav class="flex gap-4 text-sm">
          <RouterLink
            v-for="r in nav"
            :key="r.path"
            :to="r.path"
            class="text-slate-600 hover:text-slate-900"
            active-class="font-semibold text-indigo-600"
          >
            {{ r.meta?.title }}
          </RouterLink>
        </nav>
        <div class="ml-auto w-full sm:w-auto"><TickerSearch /></div>
      </div>
    </header>
    <main class="mx-auto max-w-6xl px-4 py-6">
      <RouterView />
    </main>
  </div>
</template>
