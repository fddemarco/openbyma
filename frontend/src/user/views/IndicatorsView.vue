<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import InfoTip from "@/user/components/InfoTip.vue";
import SignedChange from "@/components/SignedChange.vue";
import { api, errorMessage, type IndicatorBar, type IndicatorInfo } from "@/user/api/client";
import { formatPct } from "@/lib/calendar";
import {
  FAMILY_LABELS,
  TREND_BADGES,
  VOLATILITY_BADGES,
  compareCells,
  formatValue,
  groupByFamily,
  valueOf,
} from "@/user/lib/indicators";
import { MAX_SYMBOLS, serializeSymbols } from "@/user/lib/compare";
import { useWatchlist } from "@/user/lib/watchlist";

// The at-a-glance columns: one or two per family.
const OVERVIEW = [
  "trend_regime",
  "vol_regime",
  "rsi_14",
  "adx_14",
  "macd_hist",
  "vol_cc_20",
  "rel_volume_20",
  "avg_turnover_20",
  "zscore_20",
  "beta_60",
  "cvar_95_60",
  "cdl_score",
];

const route = useRoute();
const router = useRouter();
const watchlist = useWatchlist();

const catalog = ref<IndicatorInfo[]>([]);
const rows = ref<IndicatorBar[]>([]);
const error = ref<string | null>(null);
const loading = ref(true);

const tab = computed(() => String(route.query.tab ?? "overview"));
const search = computed(() => String(route.query.q ?? ""));
const panel = computed(() => String(route.query.panel ?? ""));
const mineOnly = computed(() => route.query.mine === "1");
const sortColumn = computed(() => String(route.query.sort ?? "avg_turnover_20"));
const descending = computed(() => route.query.dir !== "asc");

const byColumn = computed(() => new Map(catalog.value.map((info) => [info.column, info])));
const families = computed(() => groupByFamily(catalog.value));
const tabs = computed<[string, string][]>(() => [
  ["overview", "Overview"],
  ...families.value.map(([family]): [string, string] => [family, FAMILY_LABELS[family]]),
]);
const columns = computed<IndicatorInfo[]>(() => {
  if (tab.value === "overview")
    return OVERVIEW.flatMap((column) => byColumn.value.get(column) ?? []);
  return families.value.find(([family]) => family === tab.value)?.[1] ?? [];
});
const panels = computed(() =>
  [...new Set(rows.value.map((row) => row.panel).filter(Boolean))].sort(),
);
const visible = computed(() => {
  const query = search.value.trim().toUpperCase();
  return rows.value
    .filter((row) => !query || row.symbol.includes(query))
    .filter((row) => !panel.value || row.panel === panel.value)
    .filter((row) => !mineOnly.value || watchlist.isMine(row.symbol))
    .sort((left, right) =>
      compareCells(
        valueOf(left, sortColumn.value),
        valueOf(right, sortColumn.value),
        descending.value,
      ),
    );
});

const picked = ref<string[]>([]);

function togglePick(symbol: string) {
  picked.value = picked.value.includes(symbol)
    ? picked.value.filter((item) => item !== symbol)
    : [...picked.value, symbol].slice(-MAX_SYMBOLS);
}

function compareSelected() {
  router.push({ path: "/compare", query: { symbols: serializeSymbols(picked.value) } });
}

function go(query: Record<string, string | undefined>) {
  router.replace({ query: { ...route.query, ...query } });
}

function sortBy(column: string) {
  if (sortColumn.value === column) go({ dir: descending.value ? "asc" : undefined });
  else go({ sort: column, dir: undefined });
}

function ariaSort(column: string): "ascending" | "descending" | "none" {
  if (sortColumn.value !== column) return "none";
  return descending.value ? "descending" : "ascending";
}

onMounted(async () => {
  const [catalogResponse, rowsResponse] = await Promise.all([
    api.GET("/api/indicators/catalog"),
    api.GET("/api/indicators"),
  ]);
  if (catalogResponse.data) catalog.value = catalogResponse.data;
  if (rowsResponse.error) error.value = errorMessage(rowsResponse.error);
  else rows.value = rowsResponse.data;
  loading.value = false;
});
</script>

<template>
  <section class="card space-y-3">
    <div class="flex flex-wrap items-end gap-3">
      <h2 class="mr-auto text-lg font-semibold">Indicators</h2>
      <label class="text-sm">
        <span class="sr-only">Search ticker</span>
        <input
          class="input w-40"
          placeholder="Search ticker"
          :value="search"
          @input="go({ q: ($event.target as HTMLInputElement).value || undefined })"
        />
      </label>
      <label class="text-sm">
        <span class="sr-only">Panel</span>
        <select
          class="input w-44"
          :value="panel"
          @change="go({ panel: ($event.target as HTMLSelectElement).value || undefined })"
        >
          <option value="">All panels</option>
          <option v-for="name in panels" :key="name ?? ''" :value="name">{{ name }}</option>
        </select>
      </label>
      <label class="flex items-center gap-1 text-sm text-ink-2">
        <input
          type="checkbox"
          :checked="mineOnly"
          @change="go({ mine: mineOnly ? undefined : '1' })"
        />
        My instruments only
      </label>
      <button
        type="button"
        class="btn"
        :class="picked.length >= 2 ? 'btn-primary' : ''"
        :disabled="picked.length < 2"
        :title="
          picked.length < 2
            ? `Tick two to ${MAX_SYMBOLS} tickers to compare them`
            : `Compare ${picked.join(', ')}`
        "
        @click="compareSelected"
      >
        Compare ({{ picked.length }})
      </button>
    </div>

    <nav class="flex flex-wrap gap-1 border-b border-line text-sm" aria-label="Indicator family">
      <button
        v-for="[id, label] in tabs"
        :key="id"
        type="button"
        class="-mb-px border-b-2 px-3 py-1.5"
        :class="
          tab === id
            ? 'border-accent font-semibold text-accent'
            : 'border-transparent text-ink-2 hover:text-ink'
        "
        :aria-current="tab === id ? 'page' : undefined"
        @click="go({ tab: id === 'overview' ? undefined : id })"
      >
        {{ label }}
      </button>
    </nav>

    <p v-if="error" class="text-sm text-danger">{{ error }}</p>
    <p v-else-if="loading" class="text-sm text-ink-2">Loading&#x2026;</p>
    <p v-else-if="!visible.length" class="text-sm text-ink-2">
      No tickers match<template v-if="mineOnly">
        among My instruments (holdings, trades and the watchlist)</template
      >.
    </p>

    <div v-else class="overflow-x-auto">
      <table class="table whitespace-nowrap">
        <thead>
          <tr>
            <th><span class="sr-only">Pick to compare</span></th>
            <th><span class="sr-only">Watch</span></th>
            <th :aria-sort="ariaSort('symbol')">
              <button type="button" @click="sortBy('symbol')">Ticker</button>
            </th>
            <th :aria-sort="ariaSort('close')" class="text-right">
              <button type="button" @click="sortBy('close')">Close</button>
            </th>
            <th :aria-sort="ariaSort('daily_return')" class="text-right">
              <button type="button" @click="sortBy('daily_return')">1d</button>
            </th>
            <th
              v-for="info in columns"
              :key="info.column"
              :aria-sort="ariaSort(info.column)"
              class="text-right"
            >
              <span class="inline-flex items-center gap-1">
                <InfoTip :info="info" />
                <button
                  type="button"
                  class="text-ink-3 hover:text-ink"
                  :class="{ 'text-ink': sortColumn === info.column }"
                  :aria-label="`Sort by ${info.label}`"
                  @click="sortBy(info.column)"
                >
                  <template v-if="sortColumn !== info.column">&varr;</template>
                  <template v-else-if="descending">&darr;</template>
                  <template v-else>&uarr;</template>
                </button>
              </span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in visible" :key="`${row.symbol}|${row.settlement}`">
            <td class="w-6">
              <input
                type="checkbox"
                :checked="picked.includes(row.symbol)"
                :aria-label="`Pick ${row.symbol} to compare`"
                @change="togglePick(row.symbol)"
              />
            </td>
            <td class="w-6">
              <button
                type="button"
                :class="
                  watchlist.isWatched(row.symbol) ? 'text-accent' : 'text-ink-3 hover:text-ink'
                "
                :aria-pressed="watchlist.isWatched(row.symbol)"
                :aria-label="`Watch ${row.symbol}`"
                :title="
                  watchlist.isWatched(row.symbol)
                    ? 'On My instruments: click to stop watching'
                    : 'Watch on My instruments'
                "
                @click="watchlist.toggle(row.symbol)"
              >
                <template v-if="watchlist.isWatched(row.symbol)">&#x2605;</template>
                <template v-else>&#x2606;</template>
              </button>
            </td>
            <td>
              <RouterLink
                :to="{ path: `/indicators/${row.symbol}`, query: { settlement: row.settlement } }"
                class="font-semibold text-accent hover:underline"
                >{{ row.symbol }}</RouterLink
              >
              <span class="ml-1 text-xs text-ink-2">{{ row.currency ?? "" }}</span>
            </td>
            <td class="text-right num">{{ formatValue(row.close) }}</td>
            <td class="text-right">
              <SignedChange :value="row.daily_return" :text="formatPct(row.daily_return)" />
            </td>
            <td v-for="info in columns" :key="info.column" class="text-right num">
              <template v-if="info.column === 'trend_regime' && row.trend_regime">
                <span :class="TREND_BADGES[row.trend_regime].tone">
                  {{ TREND_BADGES[row.trend_regime].icon }}
                  {{ TREND_BADGES[row.trend_regime].text }}
                </span>
              </template>
              <template v-else-if="info.column === 'vol_regime' && row.vol_regime">
                {{ VOLATILITY_BADGES[row.vol_regime].icon }}
                {{ VOLATILITY_BADGES[row.vol_regime].text }}
              </template>
              <template v-else>{{ formatValue(valueOf(row, info.column), info) }}</template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="text-xs text-ink-2">
      Latest traded bar per ticker ({{ visible.length }} of {{ rows.length }}). Click &varr; to
      sort, and an underlined name for what the indicator means. Tick tickers and press Compare to
      see them side by side.
    </p>
  </section>
</template>
