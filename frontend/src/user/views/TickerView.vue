<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import InfoTip from "@/user/components/InfoTip.vue";
import InstrumentSummaryPanel from "@/user/components/InstrumentSummaryPanel.vue";
import PriceChart from "@/user/components/PriceChart.vue";
import SourceCompare from "@/user/components/SourceCompare.vue";
import SignedChange from "@/components/SignedChange.vue";
import TargetsPanel from "@/user/components/TargetsPanel.vue";
import {
  api,
  errorMessage,
  type IndicatorInfo,
  type TargetMethod,
  type TargetSet,
  type TickerIndicators,
} from "@/user/api/client";
import { formatPct } from "@/lib/calendar";
import {
  FAMILY_LABELS,
  TREND_BADGES,
  VOLATILITY_BADGES,
  formatValue,
  groupByFamily,
  parseList,
  serializeList,
  studies,
  valueOf,
} from "@/user/lib/indicators";
import { DEFAULT_HORIZONS, METHODS } from "@/user/lib/targets";

const DEFAULT_OVERLAYS = ["sma_50", "sma_200", "bollinger"];
const DEFAULT_PANES = ["rsi_14", "macd"];

const route = useRoute();
const router = useRouter();

const catalog = ref<IndicatorInfo[]>([]);
const ticker = ref<TickerIndicators | null>(null);
const error = ref<string | null>(null);
const loading = ref(false);

const symbol = computed(() => String(route.params.symbol ?? ""));
const market = computed(() => (route.query.market === "us" ? "us" : undefined));
type Tab = "chart" | "summary";
const tab = computed<Tab>(() =>
  route.query.tab === "summary" || market.value === "us" ? "summary" : "chart",
);

function selectTab(next: Tab) {
  router.replace({ query: { ...route.query, tab: next === "chart" ? undefined : next } });
}
const settlement = computed(() => String(route.query.settlement ?? "24HS"));
const overlayIds = computed(() => parseList(route.query.overlays, DEFAULT_OVERLAYS));
const paneIds = computed(() => parseList(route.query.panes, DEFAULT_PANES));
const showPatterns = computed(() => route.query.patterns !== "0");

const allStudies = computed(() => studies(catalog.value));
const colorSlots = computed(() =>
  Object.fromEntries(allStudies.value.map((study, index) => [study.id, index])),
);
const overlayChoices = computed(() => allStudies.value.filter((study) => study.pane === "price"));
const paneChoices = computed(() => allStudies.value.filter((study) => study.pane === "separate"));
const selectedOverlays = computed(() =>
  overlayChoices.value.filter((study) => overlayIds.value.includes(study.id)),
);
const selectedPanes = computed(() =>
  paneIds.value.flatMap((id) => paneChoices.value.filter((study) => study.id === id)),
);
const families = computed(() => groupByFamily(catalog.value));
const latest = computed(() => ticker.value?.bars.at(-1) ?? null);
const firstDate = computed(() => ticker.value?.bars[0]?.trade_date ?? null);
const hasIndicators = computed(() => ticker.value?.has_indicators ?? false);

function toggle(key: "overlays" | "panes", id: string) {
  const current = key === "overlays" ? overlayIds.value : paneIds.value;
  const next = current.includes(id) ? current.filter((item) => item !== id) : [...current, id];
  router.replace({ query: { ...route.query, [key]: serializeList(next) } });
}

function togglePatterns() {
  router.replace({ query: { ...route.query, patterns: showPatterns.value ? "0" : undefined } });
}

const targets = ref<TargetSet | null>(null);
const targetsError = ref<string | null>(null);
const targetMethod = computed<TargetMethod>(() => {
  const value = String(route.query.method ?? "volatility");
  return value in METHODS ? (value as TargetMethod) : "volatility";
});
const confidence = computed(() => Number(route.query.confidence ?? 0.8) || 0.8);
const asOf = computed(() => String(route.query.as_of ?? ""));

function changeTargets(change: { method?: TargetMethod; confidence?: number; asOf?: string }) {
  const query: Record<string, string | undefined> = {};
  if (change.method) query.method = change.method;
  if (change.confidence) query.confidence = String(change.confidence);
  if (change.asOf !== undefined) query.as_of = change.asOf || undefined;
  router.replace({ query: { ...route.query, ...query } });
}

async function loadTargets() {
  const { data, error: requestError } = await api.GET("/api/indicators/{symbol}/targets", {
    params: {
      path: { symbol: symbol.value },
      query: {
        settlement: settlement.value,
        method: targetMethod.value,
        confidence: confidence.value,
        horizons: DEFAULT_HORIZONS,
        as_of: asOf.value || undefined,
      },
    },
  });
  targetsError.value = requestError ? errorMessage(requestError) : null;
  targets.value = data ?? null;
}

async function load() {
  loading.value = true;
  error.value = null;
  const [catalogResponse, tickerResponse] = await Promise.all([
    catalog.value.length ? null : api.GET("/api/indicators/catalog"),
    api.GET("/api/indicators/{symbol}", {
      params: { path: { symbol: symbol.value }, query: { settlement: settlement.value } },
    }),
  ]);
  if (catalogResponse?.data) catalog.value = catalogResponse.data;
  if (tickerResponse.error) {
    error.value = errorMessage(tickerResponse.error);
    ticker.value = null;
  } else ticker.value = tickerResponse.data;
  loading.value = false;
}

onMounted(() => Promise.all([load(), loadTargets()]));
watch([symbol, settlement], () => Promise.all([load(), loadTargets()]));
watch([targetMethod, confidence, asOf], loadTargets);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <RouterLink to="/indicators" class="text-sm text-accent hover:underline"
        >&larr; Indicators</RouterLink
      >
      <h1 class="text-xl font-semibold">{{ symbol }}</h1>
      <span class="text-sm text-ink-2">
        <template v-if="market !== 'us'">{{ settlement }}</template>
        <template v-if="ticker?.currency"> &middot; {{ ticker.currency }}</template>
        <template v-if="ticker?.panel"> &middot; {{ ticker.panel }}</template>
      </span>
      <template v-if="latest">
        <span class="num text-lg">{{ formatValue(latest.close) }}</span>
        <SignedChange
          class="text-sm"
          :value="latest.daily_return"
          :text="formatPct(latest.daily_return)"
        />
        <span
          v-if="latest.trend_regime"
          class="text-sm"
          :class="TREND_BADGES[latest.trend_regime].tone"
        >
          {{ TREND_BADGES[latest.trend_regime].icon }}
          {{ TREND_BADGES[latest.trend_regime].text }}
        </span>
        <span v-if="latest.vol_regime" class="text-sm text-ink-2">
          {{ VOLATILITY_BADGES[latest.vol_regime].icon }}
          {{ VOLATILITY_BADGES[latest.vol_regime].text }}
        </span>
      </template>
      <RouterLink
        v-if="market !== 'us'"
        :to="{
          path: '/compare',
          query: { symbols: symbol, settlement: settlement === '24HS' ? undefined : settlement },
        }"
        class="btn ml-auto text-sm"
        >Compare with&#x2026;</RouterLink
      >
    </div>

    <div class="flex gap-1" role="tablist" aria-label="Ticker views">
      <button
        v-for="(label, key) in { chart: 'Chart and indicators', summary: 'Summary' }"
        :key="key"
        role="tab"
        :aria-selected="tab === key"
        :class="['btn', tab === key ? 'btn-primary' : '']"
        :disabled="key === 'chart' && market === 'us'"
        @click="selectTab(key)"
      >
        {{ label }}
      </button>
    </div>

    <InstrumentSummaryPanel
      v-if="tab === 'summary'"
      :symbol="symbol"
      :market="market"
      :targets="targets"
    />

    <template v-else>
      <p v-if="error" class="card text-sm text-danger">{{ error }}</p>
      <p v-else-if="loading && !ticker" class="text-sm text-ink-2">Loading&#x2026;</p>

      <div v-if="ticker" :class="['grid gap-4', hasIndicators ? 'lg:grid-cols-[1fr_20rem]' : '']">
        <section class="card min-w-0 space-y-3">
          <p v-if="!hasIndicators" class="text-sm text-ink-2" data-testid="no-indicators">
            Indicators and targets for {{ symbol }} have not been computed yet, so the chart shows
            the candles alone. Run the <code>indicators</code> pipeline (after
            <code>byma-candles</code> and dbt) to add them.
          </p>
          <details v-if="hasIndicators" class="text-sm" open>
            <summary class="cursor-pointer font-semibold text-ink">Indicators on the chart</summary>
            <div class="mt-2 space-y-2">
              <fieldset>
                <legend class="text-xs font-semibold text-ink-2 uppercase">On the price</legend>
                <div class="mt-1 flex flex-wrap gap-x-3 gap-y-1">
                  <label
                    v-for="study in overlayChoices"
                    :key="study.id"
                    class="inline-flex items-center gap-1"
                  >
                    <input
                      type="checkbox"
                      :checked="overlayIds.includes(study.id)"
                      @change="toggle('overlays', study.id)"
                    />
                    <InfoTip v-if="study.columns[0]" :info="study.columns[0]">{{
                      study.label
                    }}</InfoTip>
                    <template v-else>{{ study.label }}</template>
                  </label>
                  <label class="inline-flex items-center gap-1">
                    <input type="checkbox" :checked="showPatterns" @change="togglePatterns" />
                    Candlestick patterns (&#x25B2; / &#x25BC;)
                  </label>
                </div>
              </fieldset>
              <fieldset>
                <legend class="text-xs font-semibold text-ink-2 uppercase">Panes below</legend>
                <div class="mt-1 flex flex-wrap gap-x-3 gap-y-1">
                  <label
                    v-for="study in paneChoices"
                    :key="study.id"
                    class="inline-flex items-center gap-1"
                  >
                    <input
                      type="checkbox"
                      :checked="paneIds.includes(study.id)"
                      @change="toggle('panes', study.id)"
                    />
                    <InfoTip v-if="study.columns[0]" :info="study.columns[0]">{{
                      study.label
                    }}</InfoTip>
                    <template v-else>{{ study.label }}</template>
                  </label>
                </div>
              </fieldset>
            </div>
          </details>
          <PriceChart
            :bars="ticker.bars"
            :overlays="hasIndicators ? selectedOverlays : []"
            :panes="hasIndicators ? selectedPanes : []"
            :show-patterns="hasIndicators && showPatterns"
            :color-slots="colorSlots"
            :targets="hasIndicators ? targets : null"
          />
          <p class="text-xs text-ink-2">
            {{ ticker.bars.length }} traded bars, {{ firstDate }} &rarr; {{ latest?.trade_date }}.
            Scroll to zoom, drag to pan. Days without trades are left out.
            <template v-if="hasIndicators"
              >Dashed lines ahead of the analysis date are the buy, expected and sell
              targets.</template
            >
          </p>
          <TargetsPanel
            v-if="hasIndicators"
            :targets="targets"
            :error="targetsError"
            :method="targetMethod"
            :confidence="confidence"
            :as-of="asOf || (latest?.trade_date ?? '')"
            :first-date="firstDate"
            :last-date="latest?.trade_date ?? null"
            @change="changeTargets"
          />
        </section>

        <aside
          v-if="hasIndicators"
          class="card space-y-4 text-sm lg:max-h-[80rem] lg:overflow-y-auto"
        >
          <h2 class="font-semibold">Latest readings</h2>
          <section v-for="[family, infos] in families" :key="family">
            <h3 class="mb-1 text-xs font-semibold text-ink-2 uppercase">
              {{ FAMILY_LABELS[family] }}
            </h3>
            <dl class="divide-y divide-line-soft">
              <div
                v-for="info in infos"
                :key="info.column"
                class="flex items-start justify-between gap-2 py-1"
              >
                <dt class="flex items-center gap-1 text-ink-2">
                  <InfoTip :info="info" />
                </dt>
                <dd class="text-right num break-words text-ink">
                  {{ latest ? formatValue(valueOf(latest, info.column), info) : "\u2014" }}
                </dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>

      <SourceCompare :symbol="symbol" />
    </template>
  </div>
</template>
