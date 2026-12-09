<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import HelpTip from "@/components/HelpTip.vue";
import StrategyChart from "@/components/StrategyChart.vue";
import { api, errorMessage, type StrategyComparison, type StrategyDetail } from "@/lib/api/client";
import { METRICS, STRENGTH, formatMetric } from "@/lib/strategies";

const YEARS = [1, 3, 5, 10];

const list = ref<StrategyDetail[]>([]);
const comparison = ref<StrategyComparison | null>(null);
const years = ref(5);
const loading = ref(false);
const error = ref<string | null>(null);

const keys = computed(() => list.value.map((item) => item.strategy.key));
const details = computed(
  () => new Map(list.value.map((item) => [item.strategy.key, item.strategy])),
);

async function load() {
  const res = await api.GET("/api/strategies");
  if (res.data) list.value = res.data;
  else error.value = errorMessage(res.error);
}

async function compare() {
  loading.value = true;
  const res = await api.GET("/api/strategies/compare", {
    params: { query: { years: years.value } },
  });
  loading.value = false;
  if (res.data) {
    comparison.value = res.data;
    error.value = null;
  } else error.value = errorMessage(res.error);
}

watch(years, compare);
onMounted(async () => {
  await load();
  await compare();
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">Strategies</h1>
      <span class="text-sm text-slate-500">
        Named rule sets for managing your holdings, replayed on past prices: what would have
        happened, not a forecast.
      </span>
      <RouterLink to="/strategies/new" class="btn btn-primary ml-auto">New strategy</RouterLink>
    </div>

    <p v-if="error" class="card text-sm text-red-600">{{ error }}</p>

    <section class="card space-y-3">
      <div class="flex flex-wrap items-center gap-3 text-sm">
        <h2 class="font-semibold">Compare</h2>
        <label class="flex items-center gap-1 text-slate-600">
          Last
          <select v-model.number="years" class="input w-20" aria-label="Years">
            <option v-for="option in YEARS" :key="option" :value="option">{{ option }}</option>
          </select>
          years
        </label>
        <span v-if="loading" class="text-slate-400">replaying&hellip;</span>
        <span class="text-xs text-slate-500">
          Your holdings at today's values (CEDEARs as their US share), Yahoo prices in dollars
          adjusted for dividends, costs included.
        </span>
      </div>

      <table v-if="comparison" class="table" data-testid="comparison">
        <thead>
          <tr>
            <th>Strategy</th>
            <th v-for="metric in METRICS" :key="metric.key" class="text-right">
              <HelpTip :label="metric.label" :definition="metric.definition" />
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="result in [...comparison.results, comparison.benchmark]" :key="result.key">
            <td>
              <RouterLink
                v-if="details.has(result.key)"
                :to="`/strategies/${result.key}`"
                class="font-medium text-indigo-700 hover:underline"
              >
                {{ result.name }}
              </RouterLink>
              <span v-else class="text-slate-600">{{ result.name }}</span>
              <span
                v-if="details.get(result.key)"
                class="ml-2 rounded px-1.5 py-0.5 text-xs"
                :class="STRENGTH[details.get(result.key)!.strength].tone"
              >
                {{ STRENGTH[details.get(result.key)!.strength].label }}
              </span>
              <p v-if="details.get(result.key)?.summary" class="text-xs text-slate-500">
                {{ details.get(result.key)!.summary }}
              </p>
              <p
                v-if="result.status === 'ok' && result.excluded.length"
                class="text-xs text-amber-700"
                :title="result.excluded.join('\n')"
              >
                {{ result.excluded.length }} left out (hover for why)
              </p>
            </td>
            <template v-if="result.metrics">
              <td v-for="metric in METRICS" :key="metric.key" class="text-right font-mono">
                {{ formatMetric(result.metrics[metric.key], metric.percent, metric.signed) }}
              </td>
            </template>
            <td v-else :colspan="METRICS.length" class="text-sm text-slate-500">
              No result: {{ result.reason }}
            </td>
          </tr>
        </tbody>
      </table>

      <StrategyChart
        v-if="comparison"
        :results="comparison.results"
        :keys="keys"
        :benchmark="comparison.benchmark"
      />
    </section>

    <p class="text-sm text-slate-500">
      The weekly email also checks your holdings against 12 portfolio rules:
      <RouterLink to="/rules" class="text-indigo-700 hover:underline"
        >how each rule works</RouterLink
      >.
    </p>
  </div>
</template>
