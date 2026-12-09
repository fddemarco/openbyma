<script setup lang="ts">
import BrandWordmark from "@/components/BrandWordmark.vue";
import ThemeToggle from "@/components/ThemeToggle.vue";
import TickerSearch from "@/components/TickerSearch.vue";
import { onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/lib/api/client";
import { routes } from "@/router";

const nav = routes.filter((r) => r.meta);
const route = useRoute();
const unseenAlerts = ref(0);

async function loadUnseen() {
  const { data } = await api.GET("/api/alerts/unseen");
  unseenAlerts.value = data ?? 0;
}

onMounted(loadUnseen);
watch(() => route.path, loadUnseen);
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
        <RouterLink to="/" class="rounded-sm" aria-label="OpenBYMA home">
          <BrandWordmark :size="19" />
        </RouterLink>
        <div class="ml-auto flex items-center gap-2">
          <div class="w-72"><TickerSearch /></div>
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
          <span
            v-if="r.path === '/alerts' && unseenAlerts"
            class="ml-0.5 rounded-full bg-accent px-1.5 text-xs text-on-accent num"
            :aria-label="`${unseenAlerts} new alerts`"
            >{{ unseenAlerts }}</span
          >
        </RouterLink>
      </nav>
    </header>
    <main id="main" class="mx-auto max-w-6xl px-4 py-6">
      <RouterView />
    </main>
  </div>
</template>
