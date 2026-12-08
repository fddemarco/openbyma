<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import HelpTip from "@/components/HelpTip.vue";
import { api, errorMessage, type SpreadTable } from "@/lib/api/client";
import { formatCompact, formatPct } from "@/lib/calendar";
import { filterSpreads, type SpreadSort } from "@/lib/spreads";

const table = ref<SpreadTable | null>(null);
const error = ref<string | null>(null);
const loading = ref(false);
const day = ref("");
const text = ref("");
const minTurnover = ref(10_000_000);
const sort = ref<SpreadSort>("gap");

const rows = computed(() =>
  filterSpreads(table.value?.spreads ?? [], {
    text: text.value,
    minTurnover: minTurnover.value,
    sort: sort.value,
  }),
);

function money(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "-";
  return value.toLocaleString("en", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function gapTone(gap: number | null | undefined): string {
  if (gap === null || gap === undefined) return "text-slate-400";
  if (gap <= -0.02) return "text-emerald-700";
  if (gap >= 0.02) return "text-red-700";
  return "text-slate-700";
}

async function load() {
  loading.value = true;
  error.value = null;
  const res = await api.GET("/api/cedears/spreads", {
    params: { query: day.value ? { day: day.value } : {} },
  });
  loading.value = false;
  if (res.error) error.value = errorMessage(res.error);
  else table.value = res.data;
}

onMounted(load);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">CEDEAR spreads</h1>
      <span v-if="table?.trade_date" class="text-sm text-slate-500">
        {{ table.trade_date }} &middot; median
        <HelpTip
          label="implied CCL"
          definition="For each CEDEAR: pesos close times the ratio, divided by the US close. The median over all priced CEDEARs is the market's dollar rate."
          interpretation="A CEDEAR below the median is cheap in pesos compared to its US share; above it, expensive."
        />
        <span class="ml-1 font-mono">{{ money(table.median_ccl) }}</span>
      </span>
    </div>

    <form class="card flex flex-wrap items-end gap-3 text-sm" @submit.prevent="load">
      <label class="flex flex-col gap-1">
        <span class="text-slate-600">Day</span>
        <input v-model="day" type="date" class="input" aria-label="Day" />
      </label>
      <button class="btn" type="submit" :disabled="loading">
        {{ loading ? "Loading\u2026" : "Load" }}
      </button>
      <label class="flex flex-col gap-1">
        <span class="text-slate-600">Search</span>
        <input v-model="text" class="input" placeholder="Ticker or name" aria-label="Search" />
      </label>
      <label class="flex flex-col gap-1">
        <span class="text-slate-600">Min. pesos traded</span>
        <select v-model.number="minTurnover" class="input" aria-label="Minimum turnover">
          <option :value="0">Any</option>
          <option :value="1_000_000">1M</option>
          <option :value="10_000_000">10M</option>
          <option :value="100_000_000">100M</option>
        </select>
      </label>
      <label class="flex flex-col gap-1">
        <span class="text-slate-600">Sort</span>
        <select v-model="sort" class="input" aria-label="Sort">
          <option value="gap">Cheapest first</option>
          <option value="turnover">Most traded</option>
          <option value="mep">Cheapest D line</option>
          <option value="symbol">Ticker</option>
        </select>
      </label>
      <RouterLink to="/cedears" class="ml-auto text-indigo-600 hover:underline">
        Edit the mapping &rarr;
      </RouterLink>
    </form>

    <p v-if="error" class="card text-sm text-red-600">{{ error }}</p>
    <p v-else-if="table && !table.spreads.length" class="card text-sm text-slate-500">
      No CEDEAR has both prices and a ratio yet. Load the BYMA (cedears panel) and Yahoo pipelines,
      then sync the mapping.
    </p>

    <section v-if="table && table.spreads.length" class="card overflow-x-auto">
      <p class="mb-2 text-xs text-slate-500">
        {{ rows.length }} of {{ table.spreads.length }} CEDEARs shown.
        <template v-if="table.unpriced">
          {{ table.unpriced }} mapped CEDEARs had no ratio or no price on both markets that day.
        </template>
        Ratios marked ~ are estimated from prices.
      </p>
      <table class="w-full text-sm">
        <thead class="text-left text-xs text-slate-500 uppercase">
          <tr>
            <th class="py-1">CEDEAR</th>
            <th>US</th>
            <th class="text-right">Ratio</th>
            <th class="text-right">ARS close</th>
            <th class="text-right">US close</th>
            <th class="text-right">Implied CCL</th>
            <th class="text-right">
              <HelpTip
                label="vs median"
                definition="Implied CCL over the median, minus one."
                interpretation="Negative: buying the US share through this CEDEAR costs fewer pesos than average."
              />
            </th>
            <th class="text-right">
              <HelpTip
                label="D line"
                definition="The CEDEAR's dollar (MEP) price times the ratio, over the US close, minus one."
                interpretation="How much more (or less) than the US price you pay buying this CEDEAR with MEP dollars."
              />
            </th>
            <th class="text-right">ARS traded</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr v-for="row in rows" :key="row.byma_symbol">
            <td class="py-1">
              <RouterLink
                :to="`/indicators/${row.byma_symbol}`"
                class="font-medium text-indigo-600 hover:underline"
                >{{ row.byma_symbol }}</RouterLink
              >
              <span class="ml-1 text-xs text-slate-500">{{ row.name }}</span>
            </td>
            <td>{{ row.us_symbol }}</td>
            <td class="text-right font-mono">
              <template v-if="row.ratio_estimated">~</template>{{ row.ratio }}
            </td>
            <td class="text-right font-mono">{{ money(row.ars_close) }}</td>
            <td class="text-right font-mono">{{ money(row.us_close) }}</td>
            <td class="text-right font-mono">{{ money(row.implied_ccl) }}</td>
            <td class="text-right font-mono" :class="gapTone(row.gap_to_median)">
              {{ formatPct(row.gap_to_median) }}
            </td>
            <td class="text-right font-mono" :class="gapTone(row.mep_gap)">
              {{ formatPct(row.mep_gap) }}
            </td>
            <td class="text-right font-mono">{{ formatCompact(row.ars_turnover) }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
