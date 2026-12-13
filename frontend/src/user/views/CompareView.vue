<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import HelpTip from "@/components/HelpTip.vue";
import InfoTip from "@/user/components/InfoTip.vue";
import MultiLineChart, { type ChartLine } from "@/user/components/MultiLineChart.vue";
import PairChart from "@/user/components/PairChart.vue";
import TickerSearch from "@/user/components/TickerSearch.vue";
import VegaChart from "@/components/VegaChart.vue";
import {
  api,
  errorMessage,
  type IndicatorInfo,
  type IndicatorLines,
  type PairAnalysis,
  type SearchResult,
  type TickerComparison,
} from "@/user/api/client";
import { formatPct } from "@/lib/calendar";
import {
  CURRENCIES,
  DEFAULT_DAYS,
  DEFAULT_INDICATOR,
  DEFAULT_WINDOW,
  MAX_SYMBOLS,
  RANGES,
  WINDOWS,
  bestCells,
  colorSlots,
  correlationSpec,
  displayCell,
  extremes,
  formatFundamental,
  fundamentalValue,
  numericCell,
  parseCount,
  parseCurrency,
  parseSymbols,
  serializeSymbols,
  tableRows,
} from "@/user/lib/compare";
import { FAMILY_LABELS, SERIES_COLORS, formatValue, groupByFamily } from "@/user/lib/indicators";
import { activeTheme, themedColor } from "@/lib/theme";

const route = useRoute();
const router = useRouter();

const symbols = computed(() => parseSymbols(route.query.symbols));
const days = computed(() =>
  parseCount(
    route.query.days,
    DEFAULT_DAYS,
    RANGES.map((range) => range.days),
  ),
);
const currency = computed(() => parseCurrency(route.query.currency));
const settlement = computed(() => String(route.query.settlement ?? "24HS"));
const column = computed(() => String(route.query.indicator ?? DEFAULT_INDICATOR));
const pairWindow = computed(() => parseCount(route.query.window, DEFAULT_WINDOW, WINDOWS));

let slots: Record<string, number> = {};
const slotOf = computed(() => {
  slots = colorSlots(symbols.value, slots);
  return slots;
});

function swatch(symbol: string): string {
  const slot = slotOf.value[symbol] ?? 0;
  return themedColor(
    SERIES_COLORS[slot % SERIES_COLORS.length] ?? SERIES_COLORS[0]!,
    activeTheme.value,
  );
}

const catalog = ref<IndicatorInfo[]>([]);
const comparison = ref<TickerComparison | null>(null);
const indicator = ref<IndicatorLines | null>(null);
const pair = ref<PairAnalysis | null>(null);
const error = ref<string | null>(null);
const indicatorError = ref<string | null>(null);
const pairError = ref<string | null>(null);
const loading = ref(false);

const found = computed(() =>
  symbols.value.filter((symbol) => !comparison.value?.missing.includes(symbol)),
);
const first = computed(() => {
  const value = String(route.query.first ?? "");
  return found.value.includes(value) ? value : (found.value[0] ?? "");
});
const second = computed(() => {
  const value = String(route.query.second ?? "");
  if (found.value.includes(value) && value !== first.value) return value;
  return found.value.find((symbol) => symbol !== first.value) ?? "";
});

function go(query: Record<string, string | undefined>) {
  router.replace({ query: { ...route.query, ...query } });
}

function setSymbols(next: string[]) {
  go({ symbols: serializeSymbols(next) });
}

function add(result: SearchResult) {
  if (symbols.value.includes(result.symbol) || symbols.value.length >= MAX_SYMBOLS) return;
  setSymbols([...symbols.value, result.symbol]);
}

function remove(symbol: string) {
  setSymbols(symbols.value.filter((item) => item !== symbol));
}

const comparable = computed(() => {
  const allowed = new Set(comparison.value?.comparable_columns ?? []);
  return catalog.value.filter((info) => allowed.has(info.column));
});
const comparableFamilies = computed(() => groupByFamily(comparable.value));
const indicatorInfo = computed(() => catalog.value.find((info) => info.column === column.value));

function lines(source: { symbol: string; points: ChartLine["points"] }[]): ChartLine[] {
  return source.map((line) => ({
    key: line.symbol,
    label: line.symbol,
    slot: slotOf.value[line.symbol] ?? 0,
    points: line.points,
  }));
}

const priceLines = computed(() => lines(comparison.value?.prices ?? []));
const indicatorLines = computed(() => lines(indicator.value?.lines ?? []));

const latestBySymbol = computed(() =>
  Object.fromEntries((comparison.value?.latest ?? []).map((bar) => [bar.symbol, bar])),
);
const indicatorRows = computed(() =>
  groupByFamily(tableRows(catalog.value, comparison.value?.latest ?? [])),
);

function rowMarks(info: IndicatorInfo) {
  return extremes(
    found.value.map((symbol) => numericCell(latestBySymbol.value[symbol], info.column)),
  );
}

const fundamentalsBySymbol = computed(() =>
  Object.fromEntries((comparison.value?.fundamentals ?? []).map((row) => [row.symbol, row])),
);
const fundamentalColumns = computed(() =>
  found.value.filter((symbol) => fundamentalsBySymbol.value[symbol]),
);

function bestOf(key: string, better: "higher" | "lower" | null | undefined) {
  return bestCells(
    fundamentalColumns.value.map((symbol) =>
      fundamentalValue(fundamentalsBySymbol.value[symbol], key),
    ),
    better ?? null,
  );
}

const correlation = computed(() =>
  correlationSpec(comparison.value?.correlations ?? [], found.value, activeTheme.value),
);

const stats = computed(() => pair.value?.stats);

async function loadComparison() {
  comparison.value = null;
  if (!symbols.value.length) return;
  loading.value = true;
  error.value = null;
  const response = await api.GET("/api/compare", {
    params: {
      query: {
        symbols: symbols.value,
        days: days.value,
        currency: currency.value,
        settlement: settlement.value,
      },
    },
  });
  loading.value = false;
  if (response.error) error.value = errorMessage(response.error);
  else comparison.value = response.data;
}

async function loadIndicator() {
  indicator.value = null;
  indicatorError.value = null;
  if (!symbols.value.length) return;
  const response = await api.GET("/api/compare/indicator", {
    params: {
      query: {
        symbols: symbols.value,
        column: column.value,
        days: days.value,
        settlement: settlement.value,
      },
    },
  });
  if (response.error) indicatorError.value = errorMessage(response.error);
  else indicator.value = response.data;
}

async function loadPair() {
  pair.value = null;
  pairError.value = null;
  if (!first.value || !second.value) return;
  const response = await api.GET("/api/compare/pair", {
    params: {
      query: {
        first: first.value,
        second: second.value,
        days: days.value,
        currency: currency.value,
        settlement: settlement.value,
        window: pairWindow.value,
      },
    },
  });
  if (response.error) pairError.value = errorMessage(response.error);
  else pair.value = response.data;
}

onMounted(async () => {
  const response = await api.GET("/api/indicators/catalog");
  if (response.data) catalog.value = response.data;
});
watch(
  () => [symbols.value.join(","), days.value, currency.value, settlement.value],
  loadComparison,
  { immediate: true },
);
watch(() => [symbols.value.join(","), days.value, settlement.value, column.value], loadIndicator, {
  immediate: true,
});
watch(
  () => [first.value, second.value, days.value, currency.value, settlement.value, pairWindow.value],
  loadPair,
  { immediate: true },
);

function fixed(value: number | null | undefined, digits = 2): string {
  return value === null || value === undefined ? "\u2014" : value.toFixed(digits);
}
</script>

<template>
  <div class="space-y-4">
    <section class="card space-y-3">
      <div class="flex flex-wrap items-center gap-3">
        <h1 class="mr-2 text-xl font-semibold">Compare</h1>
        <ul class="flex flex-wrap items-center gap-2" aria-label="Compared tickers">
          <li
            v-for="symbol in symbols"
            :key="symbol"
            class="flex items-center gap-1.5 rounded-full border border-line bg-paper py-0.5 pr-1 pl-2.5 text-sm"
          >
            <span
              class="inline-block h-2.5 w-2.5 rounded-full"
              :style="{ backgroundColor: swatch(symbol) }"
              aria-hidden="true"
            />
            <RouterLink
              :to="{ path: `/indicators/${symbol}`, query: { settlement } }"
              class="font-semibold hover:underline"
              >{{ symbol }}</RouterLink
            >
            <button
              type="button"
              class="rounded-full px-1 text-ink-3 hover:text-ink"
              :aria-label="`Remove ${symbol}`"
              @click="remove(symbol)"
            >
              &times;
            </button>
          </li>
        </ul>
        <div v-if="symbols.length < MAX_SYMBOLS" class="w-64">
          <TickerSearch :navigate="false" placeholder="Add a ticker" @pick="add" />
        </div>
      </div>
      <div class="flex flex-wrap items-end gap-3 text-sm">
        <label class="flex flex-col gap-1" for="compare-range">
          <span class="text-ink-2">Period</span>
          <select
            id="compare-range"
            class="input"
            :value="days"
            @change="go({ days: ($event.target as HTMLSelectElement).value })"
          >
            <option v-for="range in RANGES" :key="range.days" :value="range.days">
              {{ range.label }}
            </option>
          </select>
        </label>
        <fieldset class="flex flex-col gap-1">
          <legend class="mb-1 text-ink-2">Prices in</legend>
          <div class="flex gap-1">
            <button
              v-for="option in CURRENCIES"
              :key="option.value"
              type="button"
              class="btn"
              :class="currency === option.value ? 'btn-primary' : ''"
              :aria-pressed="currency === option.value"
              @click="go({ currency: option.value === 'ARS' ? undefined : option.value })"
            >
              {{ option.label }}
            </button>
          </div>
        </fieldset>
        <p class="ml-auto max-w-md text-xs text-ink-2">
          Up to {{ MAX_SYMBOLS }} BYMA tickers. Every chart draws them together, each in its own
          color. Dollars convert peso prices at the MEP of each day.
        </p>
      </div>
    </section>

    <p v-if="!symbols.length" class="card text-sm text-ink-2">
      Add two or more tickers above, or tick them on the
      <RouterLink to="/indicators" class="link">Indicators</RouterLink> page and press Compare.
    </p>
    <p v-else-if="error" class="text-sm text-danger">{{ error }}</p>
    <p v-else-if="loading && !comparison" class="text-sm text-ink-2">Loading&#x2026;</p>

    <template v-if="comparison">
      <p v-if="comparison.missing.length && !comparison.usd_unavailable" class="text-sm text-warn">
        No prices for {{ comparison.missing.join(", ") }} in this period ({{ settlement }}).
      </p>
      <p v-if="comparison.usd_unavailable" class="text-sm text-warn">
        No MEP rate is loaded yet (run dbt after loading candles), so there are no dollar prices.
      </p>

      <section class="card space-y-2">
        <div class="flex flex-wrap items-baseline gap-2">
          <h2 class="text-lg font-semibold">Price</h2>
          <span class="text-sm text-ink-2">
            rebased to 100 on {{ comparison.start ?? "the first shared day" }}, in
            {{ currency === "USD" ? "dollars (MEP)" : "pesos" }}
          </span>
        </div>
        <MultiLineChart
          v-if="priceLines.length"
          :lines="priceLines"
          :label="`Prices of ${found.join(', ')} rebased to 100`"
        />
        <p v-else class="text-sm text-ink-2">No prices in this period.</p>
      </section>

      <section class="card space-y-2">
        <div class="flex flex-wrap items-end gap-3">
          <h2 class="text-lg font-semibold">Indicator</h2>
          <label class="text-sm" for="compare-indicator">
            <span class="sr-only">Indicator</span>
            <select
              id="compare-indicator"
              class="input"
              :value="column"
              @change="go({ indicator: ($event.target as HTMLSelectElement).value })"
            >
              <optgroup
                v-for="[family, infos] in comparableFamilies"
                :key="family"
                :label="FAMILY_LABELS[family]"
              >
                <option v-for="info in infos" :key="info.column" :value="info.column">
                  {{ info.label }}
                </option>
              </optgroup>
            </select>
          </label>
          <span v-if="indicatorInfo" class="text-sm">
            <InfoTip :info="indicatorInfo">What is {{ indicatorInfo.label }}?</InfoTip>
          </span>
          <span class="ml-auto text-xs text-ink-2">
            Indicators are computed on peso prices. Only indicators without a price or volume unit
            can share a chart.
          </span>
        </div>
        <p v-if="indicatorError" class="text-sm text-danger">{{ indicatorError }}</p>
        <MultiLineChart
          v-else-if="indicatorLines.length"
          :lines="indicatorLines"
          :label="`${indicatorInfo?.label ?? column} of ${found.join(', ')}`"
          :reference-lines="indicatorInfo?.reference_lines ?? []"
          :percent="indicatorInfo?.percent ?? false"
          height="h-64"
        />
        <p v-else-if="indicator" class="text-sm text-ink-2">
          No values for this indicator yet: run the indicators pipeline, or pick a longer period.
        </p>
      </section>

      <section v-if="found.length >= 2" class="card space-y-3">
        <div class="flex flex-wrap items-end gap-3">
          <h2 class="text-lg font-semibold">
            <HelpTip
              label="Pair"
              definition="Two tickers measured against each other: the ratio of their prices, how far it strays from its own average, and how closely their daily returns move together."
              interpretation="A ratio far outside its band (z-score beyond 2) on a cointegrated pair has tended to come back; on a pair that is not cointegrated, the gap can keep growing."
            />
          </h2>
          <label class="flex flex-col gap-1 text-sm" for="pair-first">
            <span class="text-ink-2">First</span>
            <select
              id="pair-first"
              class="input"
              :value="first"
              @change="go({ first: ($event.target as HTMLSelectElement).value })"
            >
              <option v-for="symbol in found" :key="symbol" :value="symbol">{{ symbol }}</option>
            </select>
          </label>
          <span class="pb-2 text-ink-2">against</span>
          <label class="flex flex-col gap-1 text-sm" for="pair-second">
            <span class="text-ink-2">Second</span>
            <select
              id="pair-second"
              class="input"
              :value="second"
              @change="go({ second: ($event.target as HTMLSelectElement).value })"
            >
              <option
                v-for="symbol in found.filter((item) => item !== first)"
                :key="symbol"
                :value="symbol"
              >
                {{ symbol }}
              </option>
            </select>
          </label>
          <label class="flex flex-col gap-1 text-sm" for="pair-window">
            <span class="text-ink-2">
              <HelpTip
                label="Window"
                definition="How many shared trading days the rolling average, band, z-score, correlation and beta look back."
              />
            </span>
            <select
              id="pair-window"
              class="input"
              :value="pairWindow"
              @change="go({ window: ($event.target as HTMLSelectElement).value })"
            >
              <option v-for="size in WINDOWS" :key="size" :value="size">{{ size }} days</option>
            </select>
          </label>
        </div>

        <p v-if="pairError" class="text-sm text-danger">{{ pairError }}</p>
        <template v-else-if="pair && stats">
          <p v-if="!stats.observations" class="text-sm text-ink-2">
            {{ first }} and {{ second }} never traded on the same day in this period.
          </p>
          <template v-else>
            <dl class="grid grid-cols-6 gap-3 text-sm">
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Ratio"
                    :definition="`${first} price divided by ${second} price on the latest shared day.`"
                  />
                </dt>
                <dd class="num text-base">{{ formatValue(stats.ratio ?? null) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Average ratio"
                    :definition="`The mean of the ratio over the last ${pair.window} shared days: the level the gap is measured from.`"
                  />
                </dt>
                <dd class="num text-base">{{ formatValue(stats.ratio_mean ?? null) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Gap to average"
                    definition="The ratio over its rolling average, minus 1: how much richer (positive) or cheaper (negative) the first ticker is against the second than usual."
                  />
                </dt>
                <dd class="num text-base">{{ formatPct(stats.gap) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Typical gap"
                    definition="The average size of the gap (ignoring its sign) over the whole period."
                    interpretation="Compare the gap of today with it: a gap several times the typical one is unusual for this pair."
                  />
                </dt>
                <dd class="num text-base">
                  {{ formatValue(stats.typical_gap ?? null, { percent: true }) }}
                </dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Z-score"
                    definition="The ratio minus its rolling average, in rolling standard deviations."
                    interpretation="Beyond +2 or -2 the ratio is unusually stretched; mean-reversion traders sell the rich leg and buy the cheap one there."
                  />
                </dt>
                <dd class="num text-base">{{ fixed(stats.zscore) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Relative strength"
                    definition="Change of the ratio over the last 20 and 60 shared days: how much the first ticker gained or lost against the second."
                  />
                </dt>
                <dd class="num text-base">
                  {{ formatPct(stats.relative_strength_20) }}
                  <span class="text-xs text-ink-2">20d</span>
                  &middot; {{ formatPct(stats.relative_strength_60) }}
                  <span class="text-xs text-ink-2">60d</span>
                </dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Correlation"
                    definition="Correlation of the two tickers' daily returns over the whole period (1: always move together, 0: unrelated, -1: opposite)."
                  />
                </dt>
                <dd class="num text-base">{{ fixed(stats.correlation) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Beta"
                    :definition="`How much ${first} moves, on average, for a 1% move of ${second} (daily returns over the period).`"
                  />
                </dt>
                <dd class="num text-base">{{ fixed(stats.beta) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Hedge ratio"
                    :definition="`Slope of log ${first} on log ${second} over the period: the units of ${second} that offset one unit of ${first} in a spread trade.`"
                  />
                </dt>
                <dd class="num text-base">{{ fixed(stats.hedge_ratio) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Cointegration p"
                    definition="Engle-Granger test on the log prices. Its null hypothesis is that the two are not cointegrated."
                    interpretation="Under 0.05: the spread between them has tended to return to its mean, so gaps are more likely to close. Above it: they can drift apart for good."
                  />
                </dt>
                <dd class="num text-base">
                  {{ fixed(stats.cointegration_pvalue, 3) }}
                  <span
                    v-if="
                      stats.cointegration_pvalue !== null &&
                      stats.cointegration_pvalue !== undefined
                    "
                    class="text-xs"
                    :class="stats.cointegration_pvalue < 0.05 ? 'text-ok' : 'text-ink-2'"
                  >
                    {{
                      stats.cointegration_pvalue < 0.05 ? "\u2713 cointegrated" : "not cointegrated"
                    }}
                  </span>
                </dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Spread z-score"
                    definition="The latest cointegration residual (log first - hedge ratio x log second - intercept) in standard deviations of the whole period."
                  />
                </dt>
                <dd class="num text-base">{{ fixed(stats.spread_zscore) }}</dd>
              </div>
              <div>
                <dt class="text-xs text-ink-2">
                  <HelpTip
                    label="Half-life"
                    definition="Trading days for the spread to close half its distance to its mean, from an AR(1) fit over the period."
                    interpretation="Short half-lives (a few days to a few weeks) make a gap trade practical; empty means the spread did not revert."
                  />
                </dt>
                <dd class="num text-base">
                  {{ stats.half_life ? `${stats.half_life.toFixed(1)} days` : "\u2014" }}
                </dd>
              </div>
            </dl>
            <PairChart
              :analysis="pair"
              :first-slot="slotOf[first] ?? 0"
              :second-slot="slotOf[second] ?? 1"
            />
            <p class="text-xs text-ink-2">
              {{ stats.observations }} shared trading days. Rolling figures use the last
              {{ pair.window }}; the hedge ratio, cointegration and half-life use the whole period.
            </p>
          </template>
        </template>
      </section>

      <section v-if="found.length >= 2" class="card space-y-2">
        <h2 class="text-lg font-semibold">
          <HelpTip
            label="Return correlations"
            definition="Correlation of daily returns for every pair of tickers, over the days both traded in the period."
            interpretation="Close to 1: they move together and diversify little. Low or negative: they offset each other."
          />
        </h2>
        <div class="max-w-xl">
          <VegaChart
            :spec="correlation"
            :label="`Correlation of daily returns between ${found.join(', ')}`"
            :height="Math.max(120, found.length * 44)"
          />
        </div>
      </section>

      <section class="card space-y-2">
        <h2 class="text-lg font-semibold">Indicators side by side</h2>
        <p v-if="!comparison.latest.length" class="text-sm text-ink-2">
          No indicators yet: run the indicators pipeline after loading candles and dbt.
        </p>
        <div v-else class="overflow-x-auto">
          <table class="table whitespace-nowrap">
            <thead>
              <tr>
                <th>Indicator</th>
                <th v-for="symbol in found" :key="symbol" class="text-right">
                  <span class="inline-flex items-center gap-1">
                    <span
                      class="inline-block h-2.5 w-2.5 rounded-full"
                      :style="{ backgroundColor: swatch(symbol) }"
                      aria-hidden="true"
                    />
                    {{ symbol }}
                  </span>
                  <span class="block text-xs font-normal text-ink-2">
                    {{ latestBySymbol[symbol]?.trade_date ?? "" }}
                  </span>
                </th>
              </tr>
            </thead>
            <tbody v-for="[family, infos] in indicatorRows" :key="family">
              <tr>
                <th :colspan="found.length + 1" class="bg-paper text-left text-xs text-ink-2">
                  {{ FAMILY_LABELS[family] }}
                </th>
              </tr>
              <tr v-for="info in infos" :key="info.column">
                <td>
                  <InfoTip :info="info" />
                  <button
                    v-if="comparison.comparable_columns.includes(info.column)"
                    type="button"
                    class="ml-2 text-xs text-ink-3 hover:text-accent"
                    :aria-label="`Chart ${info.label}`"
                    title="Draw it on the indicator chart"
                    @click="go({ indicator: info.column })"
                  >
                    chart
                  </button>
                </td>
                <td
                  v-for="(symbol, index) in found"
                  :key="symbol"
                  class="text-right num"
                  :class="[
                    rowMarks(info)[index] ? 'font-semibold' : '',
                    info.kind === 'label' ? 'max-w-48 text-xs whitespace-normal' : '',
                  ]"
                >
                  {{ displayCell(latestBySymbol[symbol], info) }}
                  <span
                    v-if="rowMarks(info)[index] === 'high'"
                    class="text-xs text-ink-2"
                    title="Highest of the compared tickers"
                    >&uarr;</span
                  >
                  <span
                    v-else-if="rowMarks(info)[index] === 'low'"
                    class="text-xs text-ink-2"
                    title="Lowest of the compared tickers"
                    >&darr;</span
                  >
                </td>
              </tr>
            </tbody>
          </table>
          <p class="mt-2 text-xs text-ink-2">
            Latest bar of each ticker. &uarr; marks the highest value of a row and &darr; the
            lowest; whether high is good depends on the indicator.
          </p>
        </div>
      </section>

      <section class="card space-y-2">
        <h2 class="text-lg font-semibold">Fundamentals</h2>
        <p v-if="!fundamentalColumns.length" class="text-sm text-ink-2">
          No Yahoo fundamentals for these tickers yet. The weekly Yahoo pipeline reads them for
          CEDEARs (from the US share) and local stocks (as <span class="num">GGAL.BA</span>).
        </p>
        <div v-else class="overflow-x-auto">
          <table class="table whitespace-nowrap">
            <thead>
              <tr>
                <th>Metric</th>
                <th v-for="symbol in fundamentalColumns" :key="symbol" class="text-right">
                  <span class="inline-flex items-center gap-1">
                    <span
                      class="inline-block h-2.5 w-2.5 rounded-full"
                      :style="{ backgroundColor: swatch(symbol) }"
                      aria-hidden="true"
                    />
                    {{ symbol }}
                  </span>
                  <span class="block text-xs font-normal text-ink-2">
                    {{ fundamentalsBySymbol[symbol]?.source_symbol }} &middot;
                    {{ fundamentalsBySymbol[symbol]?.as_of }}
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td class="text-ink-2">Sector</td>
                <td v-for="symbol in fundamentalColumns" :key="symbol" class="text-right">
                  {{ fundamentalsBySymbol[symbol]?.sector ?? "-" }}
                </td>
              </tr>
              <tr v-for="metric in comparison.fundamental_metrics" :key="metric.key">
                <td>
                  <HelpTip
                    :label="metric.label"
                    :definition="metric.definition"
                    :interpretation="
                      metric.better ? `Usually better when ${metric.better}.` : undefined
                    "
                  />
                </td>
                <td
                  v-for="(symbol, index) in fundamentalColumns"
                  :key="symbol"
                  class="text-right num"
                  :class="bestOf(metric.key, metric.better)[index] ? 'font-semibold' : ''"
                >
                  {{
                    formatFundamental(
                      fundamentalValue(fundamentalsBySymbol[symbol], metric.key),
                      metric.unit,
                    )
                  }}
                  <template v-if="metric.unit === 'money'">
                    <span class="text-xs text-ink-2">{{
                      fundamentalsBySymbol[symbol]?.currency ?? ""
                    }}</span>
                  </template>
                  <span
                    v-if="bestOf(metric.key, metric.better)[index]"
                    class="text-xs text-ok"
                    :title="`Best of the compared tickers (${metric.better} is better)`"
                    >&#x2713;</span
                  >
                </td>
              </tr>
            </tbody>
          </table>
          <p class="mt-2 text-xs text-ink-2">
            Newest Yahoo profile of each ticker. &#x2713; marks the best value where the metric has
            a direction. Local stocks report in pesos, CEDEARs in dollars.
          </p>
        </div>
      </section>
    </template>
  </div>
</template>
