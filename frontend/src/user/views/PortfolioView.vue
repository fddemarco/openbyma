<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import EquityChart from "@/user/components/EquityChart.vue";
import HelpTip from "@/components/HelpTip.vue";
import RiskCapPicker from "@/user/components/RiskCapPicker.vue";
import {
  api,
  errorMessage,
  type ExperimentInfo,
  type PortfolioResult,
  type RiskMeasureInfo,
  type Strategy,
  type StrategyInfo,
  type UniverseTicker,
} from "@/user/api/client";
import { formatCompact } from "@/lib/calendar";
import { formatValue } from "@/user/lib/indicators";
import { activeTheme, themedColor } from "@/lib/theme";
import {
  CURRENCY_CHOICES,
  METRICS,
  PANEL_CHOICES,
  RISK_BAND_CLASSES,
  RISK_BAND_LABELS,
  bestStrategy,
  formFromQuery,
  heldTickers,
  queryFromForm,
  requestFromForm,
  riskBand,
  strategyStyle,
  universeFromForm,
  weightOf,
  type PortfolioForm,
} from "@/user/lib/portfolio";

const PREVIEW_DEBOUNCE_MS = 300;

const route = useRoute();
const router = useRouter();
const form = computed(() => formFromQuery(route.query));

const strategyInfos = ref<StrategyInfo[]>([]);
const riskMeasures = ref<RiskMeasureInfo[]>([]);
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
// The cap of the shown result, which may differ from the form's after an edit.
const resultCap = computed(() => succeeded.value.find((strategy) => strategy.risk)?.risk ?? null);
const resultCapInfo = computed(() =>
  riskMeasures.value.find((info) => info.measure === resultCap.value?.measure),
);
const runnable = computed(() =>
  form.value.strategies.filter(
    (strategy) =>
      form.value.riskLimit !== null ||
      !strategyInfos.value.find((info) => info.strategy === strategy)?.needs_cap,
  ),
);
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
  const [infos, info, measures] = await Promise.all([
    api.GET("/api/portfolio/strategies"),
    api.GET("/api/portfolio/experiments"),
    api.GET("/api/portfolio/risk-measures"),
  ]);
  strategyInfos.value = infos.data ?? [];
  riskMeasures.value = measures.data ?? [];
  experiments.value = info.data ?? null;
  await previewUniverse();
});

onBeforeUnmount(() => clearTimeout(previewTimer));
</script>

<template>
  <div class="space-y-4">
    <div class="grid gap-4 lg:grid-cols-2">
      <section class="card space-y-3 text-sm" aria-labelledby="universe-title">
        <h2 id="universe-title" class="text-lg font-semibold">Universe</h2>
        <fieldset>
          <legend class="text-xs font-semibold text-ink-2 uppercase">Panels</legend>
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
          <legend class="flex items-center gap-1 text-xs font-semibold text-ink-2 uppercase">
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
            <span class="flex items-center gap-1 text-xs text-ink-2">
              <HelpTip
                label="Minimum average turnover"
                definition="Average daily traded value (close × volume, zero on days without trades) over the liquidity lookback, in the ticker's currency."
                interpretation="The main liquidity filter: low-volume tickers are hard to trade at the quoted price."
                >Min avg turnover</HelpTip
              >
              (millions / day)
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
            <span class="flex items-center gap-1 text-xs text-ink-2">
              <HelpTip
                label="Minimum days traded"
                definition="Share of the lookback's market days the ticker traded on."
                interpretation="Tickers that skip days have stale prices that understate their risk."
                >Min days traded</HelpTip
              >
              (%)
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
            <span class="text-xs text-ink-2">Liquidity lookback (bars)</span>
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
            <span class="text-xs text-ink-2">Max tickers (most liquid)</span>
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
        <p v-if="universeError" class="text-danger">{{ universeError }}</p>
        <template v-else>
          <p class="text-ink-2">
            <strong>{{ included.length }}</strong> ticker(s) included, {{ excluded.length }}
            excluded.
            <button
              v-if="excluded.length"
              type="button"
              class="text-accent hover:underline"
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
                  :class="ticker.included ? '' : 'text-ink-3'"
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
                  <td class="text-right num">{{ formatCompact(ticker.avg_turnover) }}</td>
                  <td class="text-right num">{{ percent(ticker.traded_share, 0) }}</td>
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
          <legend class="text-xs font-semibold text-ink-2 uppercase">Strategies</legend>
          <div class="mt-1 grid gap-1 sm:grid-cols-2">
            <label
              v-for="info in strategyInfos"
              :key="info.strategy"
              class="inline-flex items-center gap-1"
            >
              <input
                type="checkbox"
                :checked="form.strategies.includes(info.strategy)"
                :disabled="info.needs_cap && form.riskLimit === null"
                :title="
                  info.needs_cap && form.riskLimit === null
                    ? 'Pick a risk cap to run it'
                    : undefined
                "
                @change="update({ strategies: toggleIn(form.strategies, info.strategy) })"
              />
              <span
                class="inline-block w-3 border-t-2"
                :class="strategyStyle(info.strategy).dashed ? 'border-dashed' : ''"
                :style="{
                  borderColor: themedColor(strategyStyle(info.strategy).color, activeTheme),
                }"
                aria-hidden="true"
              />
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
            <span class="flex items-center gap-1 text-xs text-ink-2">
              <HelpTip
                label="Walk-forward backtest"
                definition="Each strategy is fit on the last `train` bars, held for the next `test` bars, then refit and rolled forward. Only the held periods count."
                interpretation="Out-of-sample results: what the strategy would have earned without hindsight."
                >Train</HelpTip
              >
              (bars)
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
            <span class="text-xs text-ink-2">Rebalance every (bars)</span>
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
            <span class="text-xs text-ink-2">Max weight (%)</span>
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
        <RiskCapPicker
          :measures="riskMeasures"
          :strategies="strategyInfos"
          :measure="form.riskMeasure"
          :limit="form.riskLimit"
          @change="update"
        />
        <button
          type="button"
          class="btn btn-primary"
          :disabled="running || included.length < 2 || !runnable.length"
          @click="optimize"
        >
          {{ running ? "Optimizing…" : "Run backtest" }}
        </button>
        <p v-if="runError" class="text-danger">{{ runError }}</p>
        <p class="text-xs text-ink-2">
          Long-only and fully invested, with or without a risk cap (no cash sleeve). Backtests
          ignore commissions and taxes; past results don't predict future ones.
        </p>
      </section>
    </div>

    <template v-if="result">
      <section class="card space-y-3 text-sm" aria-labelledby="results-title">
        <h2 id="results-title" class="text-lg font-semibold">Out-of-sample results</h2>
        <p class="text-ink-2">
          {{ result.start }} → {{ result.end }} · {{ result.observations }} days of returns on
          {{ result.universe.filter((ticker) => ticker.included).length }} tickers. Growth of 1,
          rebalanced every {{ form.testBars }} bars.
        </p>
        <EquityChart :strategies="succeeded" :benchmark="result.benchmark" />
        <p v-for="item in failed" :key="item.strategy" class="text-danger">
          ✕ {{ item.label }} failed: {{ item.error }}
        </p>
        <div class="overflow-x-auto">
          <table class="table whitespace-nowrap">
            <thead>
              <tr>
                <th>
                  Strategy
                  <template v-if="resultCap && resultCapInfo">
                    &middot;
                    <HelpTip
                      label="Risk vs cap"
                      meta="Risk cap check"
                      :definition="`${resultCapInfo.label} of the out-of-sample backtest, colored by the profile it falls in, against the cap of ${percent(resultCap.limit)}. Below it: how many rebalances were over the cap on their own training window.`"
                      interpretation="Capped strategies are only over on windows where no mix could meet the cap; they then hold the least risky mix. Uncapped strategies are flagged, not changed. Out-of-sample risk can exceed the cap: the cap is set on past data, and drawdowns deepen over longer periods."
                    />
                  </template>
                </th>
                <th v-for="metric in METRICS" :key="metric.key" class="text-right">
                  <span class="inline-flex items-center gap-1">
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
                <td>
                  {{ item.label }}
                  <div v-if="item.risk && resultCapInfo" class="mt-1">
                    <span
                      v-if="item.risk.realized !== null"
                      class="rounded border px-1.5 py-0.5 text-xs num"
                      :class="RISK_BAND_CLASSES[riskBand(item.risk.realized, resultCapInfo)]"
                      :title="RISK_BAND_LABELS[riskBand(item.risk.realized, resultCapInfo)]"
                    >
                      {{ percent(item.risk.realized) }}
                      &middot;
                      {{ RISK_BAND_LABELS[riskBand(item.risk.realized, resultCapInfo)] }}
                    </span>
                    <span
                      class="ml-1 text-xs"
                      :class="item.risk.breached ? 'text-danger' : 'text-ok'"
                    >
                      {{ item.risk.breached ? "\u2715 over the cap" : "\u2713 under the cap" }}
                    </span>
                    <span class="block text-xs text-ink-2">
                      {{ item.risk.enforced ? "capped" : "not capped" }} &middot; over on
                      {{ item.risk.windows_over_cap }} of {{ item.risk.windows }} rebalances
                    </span>
                  </div>
                </td>
                <td v-for="metric in METRICS" :key="metric.key" class="text-right num">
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
        <p class="text-xs text-ink-2">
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
                <td v-for="item in succeeded" :key="item.strategy" class="relative text-right num">
                  <span
                    class="absolute inset-y-1 right-0 rounded-l bg-accent-soft"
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
      <p v-if="result?.experiment" class="text-ink">
        This run was logged to trackio project <code>{{ result.experiment.project }}</code> as group
        <code>{{ result.experiment.group }}</code> (one run per strategy, with its settings, metrics
        and equity curve).
      </p>
      <p class="text-ink-2">
        Every backtest is recorded locally in <code>{{ experiments?.directory }}</code
        >. Start the dashboard with <code>{{ experiments?.command }}</code> to compare runs, then
        <a
          v-if="dashboardUrl"
          :href="dashboardUrl"
          target="_blank"
          rel="noopener"
          class="text-accent hover:underline"
          >open it ↗</a
        >.
      </p>
      <details>
        <summary class="cursor-pointer text-ink">Show the dashboard here</summary>
        <iframe
          v-if="dashboardUrl"
          :src="dashboardUrl"
          title="trackio dashboard"
          class="mt-2 h-[36rem] w-full rounded border border-line"
        />
      </details>
    </section>
  </div>
</template>
