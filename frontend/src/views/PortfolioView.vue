<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import EquityChart from "@/components/EquityChart.vue";
import HelpTip from "@/components/HelpTip.vue";
import {
  api,
  errorMessage,
  type ExperimentInfo,
  type PortfolioResult,
  type Strategy,
  type StrategyInfo,
  type UniverseTicker,
} from "@/lib/api/client";
import { formatCompact } from "@/lib/calendar";
import { formatValue } from "@/lib/indicators";
import {
  CURRENCY_CHOICES,
  METRICS,
  PANEL_CHOICES,
  bestStrategy,
  formFromQuery,
  heldTickers,
  queryFromForm,
  requestFromForm,
  strategyStyle,
  universeFromForm,
  weightOf,
  type PortfolioForm,
} from "@/lib/portfolio";

const PREVIEW_DEBOUNCE_MS = 300;

const route = useRoute();
const router = useRouter();
const form = computed(() => formFromQuery(route.query));

const strategyInfos = ref<StrategyInfo[]>([]);
const universe = ref<UniverseTicker[]>([]);
const universeError = ref<string | null>(null);
const result = ref<PortfolioResult | null>(null);
const runError = ref<string | null>(null);
const running = ref(false);
const experiments = ref<ExperimentInfo | null>(null);
const showExcluded = ref(false);

const included = computed(() => universe.value.filter((ticker) => ticker.included));
const excluded = computed(() => universe.value.filter((ticker) => !ticker.included));
const succeeded = computed(() =>
  (result.value?.strategies ?? []).filter((strategy) => strategy.metrics),
);
const failed = computed(() =>
  (result.value?.strategies ?? []).filter((strategy) => strategy.error),
);
const held = computed(() => heldTickers(succeeded.value));
const dashboardUrl = computed(() => {
  const base = result.value?.experiment?.dashboard_url ?? experiments.value?.dashboard_url;
  const project = result.value?.experiment?.project ?? experiments.value?.project;
  return base && project ? `${base}/?project=${encodeURIComponent(project)}` : null;
});

function update(change: Partial<PortfolioForm>) {
  const next = { ...form.value, ...change };
  router.replace({ query: queryFromForm(next) });
}

function toggleIn<T>(values: T[], value: T): T[] {
  return values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
}

function numberFrom(event: Event, scale = 1): number {
  return Number((event.target as HTMLInputElement).value) * scale;
}

let previewTimer: ReturnType<typeof setTimeout> | undefined;
let previewRequest = 0;

async function previewUniverse() {
  const request = ++previewRequest;
  const { data, error } = await api.POST("/api/portfolio/universe", {
    body: universeFromForm(form.value),
  });
  if (request !== previewRequest) return;
  universeError.value = error ? errorMessage(error) : null;
  universe.value = data ?? [];
}

async function optimize() {
  running.value = true;
  runError.value = null;
  const { data, error } = await api.POST("/api/portfolio/optimize", {
    body: requestFromForm(form.value),
  });
  running.value = false;
  if (error) runError.value = errorMessage(error);
  else result.value = data;
}

function percent(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined ? "—" : `${(value * 100).toFixed(digits)}%`;
}

function strategyLabel(strategy: Strategy): string {
  return strategyInfos.value.find((info) => info.strategy === strategy)?.label ?? strategy;
}

watch(
  () => universeFromForm(form.value),
  () => {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(previewUniverse, PREVIEW_DEBOUNCE_MS);
  },
  { deep: true },
);

onMounted(async () => {
  const [infos, info] = await Promise.all([
    api.GET("/api/portfolio/strategies"),
    api.GET("/api/portfolio/experiments"),
  ]);
  strategyInfos.value = infos.data ?? [];
  experiments.value = info.data ?? null;
  await previewUniverse();
});
</script>

<template>
  <div class="space-y-4">
    <div class="grid gap-4 lg:grid-cols-2">
      <section class="card space-y-3 text-sm" aria-labelledby="universe-title">
        <h2 id="universe-title" class="text-lg font-semibold">Universe</h2>
        <fieldset>
          <legend class="text-xs font-semibold text-slate-500 uppercase">Panels</legend>
          <div class="mt-1 flex flex-wrap gap-x-3 gap-y-1">
            <label v-for="panel in PANEL_CHOICES" :key="panel" class="inline-flex gap-1">
              <input
                type="checkbox"
                :checked="form.panels.includes(panel)"
                @change="update({ panels: toggleIn(form.panels, panel) })"
              />
              {{ panel }}
            </label>
          </div>
        </fieldset>
        <fieldset>
          <legend class="flex items-center gap-1 text-xs font-semibold text-slate-500 uppercase">
            Currencies
            <HelpTip
              label="Currencies"
              definition="ARS tickers trade in pesos; D tickers (MEP) in USD, C tickers (cable) in EXT."
              interpretation="Returns in different currencies don't mix in one portfolio, so pick one."
            />
          </legend>
          <div class="mt-1 flex flex-wrap gap-x-3">
            <label v-for="currency in CURRENCY_CHOICES" :key="currency" class="inline-flex gap-1">
              <input
                type="checkbox"
                :checked="form.currencies.includes(currency)"
                @change="update({ currencies: toggleIn(form.currencies, currency) })"
              />
              {{ currency }}
            </label>
          </div>
        </fieldset>
        <div class="grid grid-cols-2 gap-3">
          <label class="flex flex-col gap-0.5" for="min-turnover">
            <span class="flex items-center gap-1 text-xs text-slate-500">
              Min avg turnover (millions / day)
              <HelpTip
                label="Minimum average turnover"
                definition="Average daily traded value (close × volume, zero on days without trades) over the liquidity lookback, in the ticker's currency."
                interpretation="The main liquidity filter: low-volume tickers are hard to trade at the quoted price."
              />
            </span>
            <input
              id="min-turnover"
              class="input"
              type="number"
              min="0"
              step="1"
              :value="form.minAvgTurnover / 1e6"
              @change="update({ minAvgTurnover: numberFrom($event, 1e6) })"
            />
          </label>
          <label class="flex flex-col gap-0.5" for="min-traded">
            <span class="flex items-center gap-1 text-xs text-slate-500">
              Min days traded (%)
              <HelpTip
                label="Minimum days traded"
                definition="Share of the lookback's market days the ticker traded on."
                interpretation="Tickers that skip days have stale prices that understate their risk."
              />
            </span>
            <input
              id="min-traded"
              class="input"
              type="number"
              min="0"
              max="100"
              step="5"
              :value="Math.round(form.minTradedShare * 100)"
              @change="update({ minTradedShare: numberFrom($event, 0.01) })"
            />
          </label>
          <label class="flex flex-col gap-0.5">
            <span class="text-xs text-slate-500">Liquidity lookback (bars)</span>
            <input
              class="input"
              type="number"
              min="20"
              max="730"
              :value="form.lookbackBars"
              @change="update({ lookbackBars: numberFrom($event) })"
            />
          </label>
          <label class="flex flex-col gap-0.5">
            <span class="text-xs text-slate-500">Max tickers (most liquid)</span>
            <input
              class="input"
              type="number"
              min="2"
              max="100"
              :value="form.maxAssets"
              @change="update({ maxAssets: numberFrom($event) })"
            />
          </label>
        </div>
        <p v-if="universeError" class="text-red-600">{{ universeError }}</p>
        <template v-else>
          <p class="text-slate-600">
            <strong>{{ included.length }}</strong> ticker(s) included, {{ excluded.length }}
            excluded.
            <button
              v-if="excluded.length"
              type="button"
              class="text-indigo-700 hover:underline"
              @click="showExcluded = !showExcluded"
            >
              {{ showExcluded ? "Hide" : "Show" }} excluded
            </button>
          </p>
          <div class="max-h-72 overflow-y-auto">
            <table class="table whitespace-nowrap">
              <thead>
                <tr>
                  <th>Ticker</th>
                  <th class="text-right">Avg turnover</th>
                  <th class="text-right">Days traded</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="ticker in showExcluded ? universe : included"
                  :key="ticker.symbol"
                  :class="ticker.included ? '' : 'text-slate-400'"
                >
                  <td>
                    <RouterLink
                      :to="{
                        path: `/indicators/${ticker.symbol}`,
                        query: { settlement: ticker.settlement },
                      }"
                      class="font-semibold hover:underline"
                      >{{ ticker.symbol }}</RouterLink
                    >
                    <span class="ml-1 text-xs">{{ ticker.currency ?? "" }}</span>
                  </td>
                  <td class="text-right font-mono">{{ formatCompact(ticker.avg_turnover) }}</td>
                  <td class="text-right font-mono">{{ percent(ticker.traded_share, 0) }}</td>
                  <td>{{ ticker.included ? "✓ included" : `✕ ${ticker.reason}` }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </section>

      <section class="card space-y-3 text-sm" aria-labelledby="strategies-title">
        <h2 id="strategies-title" class="text-lg font-semibold">Strategies and backtest</h2>
        <fieldset>
          <legend class="text-xs font-semibold text-slate-500 uppercase">Strategies</legend>
          <div class="mt-1 grid gap-1 sm:grid-cols-2">
            <label
              v-for="info in strategyInfos"
              :key="info.strategy"
              class="inline-flex items-center gap-1"
            >
              <input
                type="checkbox"
                :checked="form.strategies.includes(info.strategy)"
                @change="update({ strategies: toggleIn(form.strategies, info.strategy) })"
              />
              <span
                class="inline-block w-3 border-t-2"
                :class="strategyStyle(info.strategy).dashed ? 'border-dashed' : ''"
                :style="{ borderColor: strategyStyle(info.strategy).color }"
                aria-hidden="true"
              />
              {{ info.label }}
              <HelpTip
                :label="info.label"
                meta="Portfolio strategy"
                :definition="info.description"
              />
            </label>
          </div>
        </fieldset>
        <div class="grid grid-cols-3 gap-3">
          <label class="flex flex-col gap-0.5" for="train-bars">
            <span class="flex items-center gap-1 text-xs text-slate-500">
              Train (bars)
              <HelpTip
                label="Walk-forward backtest"
                definition="Each strategy is fit on the last `train` bars, held for the next `test` bars, then refit and rolled forward. Only the held periods count."
                interpretation="Out-of-sample results: what the strategy would have earned without hindsight."
              />
            </span>
            <input
              id="train-bars"
              class="input"
              type="number"
              min="20"
              max="500"
              :value="form.trainBars"
              @change="update({ trainBars: numberFrom($event) })"
            />
          </label>
          <label class="flex flex-col gap-0.5">
            <span class="text-xs text-slate-500">Rebalance every (bars)</span>
            <input
              class="input"
              type="number"
              min="1"
              max="250"
              :value="form.testBars"
              @change="update({ testBars: numberFrom($event) })"
            />
          </label>
          <label class="flex flex-col gap-0.5">
            <span class="text-xs text-slate-500">Max weight (%)</span>
            <input
              class="input"
              type="number"
              min="1"
              max="100"
              :value="Math.round(form.maxWeight * 100)"
              @change="update({ maxWeight: numberFrom($event, 0.01) })"
            />
          </label>
        </div>
        <button
          type="button"
          class="btn btn-primary"
          :disabled="running || included.length < 2 || !form.strategies.length"
          @click="optimize"
        >
          {{ running ? "Optimizing…" : "Run backtest" }}
        </button>
        <p v-if="runError" class="text-red-600">{{ runError }}</p>
        <p class="text-xs text-slate-500">
          Long-only and fully invested. Backtests ignore commissions and taxes; past results don't
          predict future ones.
        </p>
      </section>
    </div>

    <template v-if="result">
      <section class="card space-y-3 text-sm" aria-labelledby="results-title">
        <h2 id="results-title" class="text-lg font-semibold">Out-of-sample results</h2>
        <p class="text-slate-600">
          {{ result.start }} → {{ result.end }} · {{ result.observations }} days of returns on
          {{ result.universe.filter((ticker) => ticker.included).length }} tickers. Growth of 1,
          rebalanced every {{ form.testBars }} bars.
        </p>
        <EquityChart :strategies="succeeded" :benchmark="result.benchmark" />
        <p v-for="item in failed" :key="item.strategy" class="text-red-600">
          ✕ {{ item.label }} failed: {{ item.error }}
        </p>
        <div class="overflow-x-auto">
          <table class="table whitespace-nowrap">
            <thead>
              <tr>
                <th>Strategy</th>
                <th v-for="metric in METRICS" :key="metric.key" class="text-right">
                  <span class="inline-flex items-center gap-1">
                    {{ metric.label }}
                    <HelpTip
                      :label="metric.label"
                      meta="Backtest metric"
                      :definition="metric.definition"
                      :interpretation="metric.interpretation"
                    />
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in succeeded" :key="item.strategy">
                <td>{{ item.label }}</td>
                <td v-for="metric in METRICS" :key="metric.key" class="text-right font-mono">
                  {{
                    metric.percent
                      ? percent(item.metrics?.[metric.key])
                      : formatValue(item.metrics?.[metric.key] ?? null)
                  }}
                  <span
                    v-if="bestStrategy(succeeded, metric) === item.strategy"
                    title="Best of the strategies"
                    aria-label="best"
                    >★</span
                  >
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="card space-y-2 text-sm" aria-labelledby="weights-title">
        <h2 id="weights-title" class="text-lg font-semibold">Allocation to hold now</h2>
        <p class="text-xs text-slate-500">
          Each strategy refit on the latest {{ form.trainBars }} bars. Bars show the weight.
        </p>
        <div class="overflow-x-auto">
          <table class="table whitespace-nowrap">
            <thead>
              <tr>
                <th>Ticker</th>
                <th v-for="item in succeeded" :key="item.strategy" class="text-right">
                  {{ strategyLabel(item.strategy) }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="symbol in held" :key="symbol">
                <td>
                  <RouterLink
                    :to="{ path: `/indicators/${symbol}`, query: { settlement: '24HS' } }"
                    class="font-semibold hover:underline"
                    >{{ symbol }}</RouterLink
                  >
                </td>
                <td
                  v-for="item in succeeded"
                  :key="item.strategy"
                  class="relative text-right font-mono"
                >
                  <span
                    class="absolute inset-y-1 right-0 rounded-l bg-blue-100"
                    :style="{ width: `${(weightOf(item, symbol) ?? 0) * 100}%` }"
                    aria-hidden="true"
                  />
                  <span class="relative">{{ percent(weightOf(item, symbol)) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <section class="card space-y-2 text-sm" aria-labelledby="experiments-title">
      <h2 id="experiments-title" class="text-lg font-semibold">Experiments (trackio)</h2>
      <p v-if="result?.experiment" class="text-slate-700">
        This run was logged to trackio project <code>{{ result.experiment.project }}</code> as group
        <code>{{ result.experiment.group }}</code> (one run per strategy, with its settings, metrics
        and equity curve).
      </p>
      <p class="text-slate-600">
        Every backtest is recorded locally in <code>{{ experiments?.directory }}</code
        >. Start the dashboard with <code>{{ experiments?.command }}</code> to compare runs, then
        <a
          v-if="dashboardUrl"
          :href="dashboardUrl"
          target="_blank"
          rel="noopener"
          class="text-indigo-700 hover:underline"
          >open it ↗</a
        >.
      </p>
      <details>
        <summary class="cursor-pointer text-slate-700">Show the dashboard here</summary>
        <iframe
          v-if="dashboardUrl"
          :src="dashboardUrl"
          title="trackio dashboard"
          class="mt-2 h-[36rem] w-full rounded border border-slate-200"
        />
      </details>
    </section>
  </div>
</template>
