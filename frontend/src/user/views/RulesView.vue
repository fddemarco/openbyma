<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { api, errorMessage, type PortfolioRule } from "@/user/api/client";
import { RULE_SECTIONS } from "@/user/lib/holdings";

const route = useRoute();
const rules = ref<PortfolioRule[]>([]);
const error = ref<string | null>(null);

const groups = computed(() =>
  Object.entries(RULE_SECTIONS).map(([key, title]) => ({
    key,
    title,
    rules: rules.value.filter((rule) => rule.section === key),
  })),
);

onMounted(async () => {
  const res = await api.GET("/api/holdings/rules");
  if (res.data) rules.value = res.data;
  else error.value = errorMessage(res.error);
  // The email links to /rules#<section>; the target exists only after the rules load.
  await nextTick();
  if (route.hash) document.getElementById(route.hash.slice(1))?.scrollIntoView();
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">Portfolio rules</h1>
      <span class="text-sm text-ink-2">
        What the weekly email checks on your holdings, how, and why. Thresholds are set on the
        Holdings page and in the Summary criteria.
      </span>
    </div>
    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>
    <section v-for="group in groups" :id="group.key" :key="group.key" class="space-y-2">
      <h2 class="text-lg font-semibold">{{ group.title }}</h2>
      <article
        v-for="rule in group.rules"
        :id="rule.key"
        :key="rule.key"
        class="card space-y-1 text-sm"
      >
        <div class="flex items-baseline gap-2">
          <h3 class="font-semibold">{{ rule.name }}</h3>
          <span class="text-xs text-ink-2">{{ rule.strength }}</span>
        </div>
        <p><span class="font-medium">When:</span> {{ rule.trigger }}</p>
        <p><span class="font-medium">How:</span> {{ rule.logic }}</p>
        <p><span class="font-medium">Why:</span> {{ rule.evidence }}</p>
        <p v-if="rule.settings.length" class="text-ink-2">
          <span class="font-medium">Settings:</span> {{ rule.settings.join("; ") }}
        </p>
        <ul class="list-disc pl-5 text-xs text-ink-2">
          <li v-for="reference in rule.references" :key="reference">{{ reference }}</li>
        </ul>
      </article>
    </section>
  </div>
</template>
