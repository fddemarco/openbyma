<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import AddAlert from "@/user/components/AddAlert.vue";
import DrawdownChart from "@/user/components/DrawdownChart.vue";
import HelpTip from "@/components/HelpTip.vue";
import IncubationPanel from "@/user/components/IncubationPanel.vue";
import MonthlyReturns from "@/user/components/MonthlyReturns.vue";
import StrategyChart from "@/user/components/StrategyChart.vue";
import SweepPanel from "@/user/components/SweepPanel.vue";
import UncertaintyPanel from "@/user/components/UncertaintyPanel.vue";
import {
  api,
  errorMessage,
  type InvestmentStrategy,
  type StrategyBacktest,
  type StrategyDetail,
} from "@/user/api/client";
import { parseHorizons } from "@/user/lib/summary";
import {
  METRICS,
  MORE_METRICS,
  STRENGTH,
  WEIGHTING,
  blankStrategy,
  confidenceText,
  duplicate,
  formatAssets,
  formatComponents,
  formatMetric,
  formatPercent,
  parseAssets,
  parseComponents,
  slugify,
} from "@/user/lib/strategies";

const route = useRoute();
const router = useRouter();

const detail = ref<StrategyDetail | null>(null);
const draft = ref<InvestmentStrategy | null>(null);
const result = ref<StrategyBacktest | null>(null);
const years = ref(5);
const error = ref<string | null>(null);
const busy = ref(false);
const editing = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;

const key = computed(() => String(route.params.key));
const creating = computed(() => key.value === "new");
const strategy = computed(() => (editing.value ? draft.value : detail.value?.strategy) ?? null);

async function load() {
  error.value = null;
  result.value = null;
  if (creating.value) {
    const from = route.query.from ? String(route.query.from) : null;
    const source = from
      ? (await api.GET("/api/strategies/{key}", { params: { path: { key: from } } })).data
      : null;
    detail.value = null;
    draft.value = source ? duplicate(source.strategy) : blankStrategy();
    editing.value = true;
    return;
  }
  const res = await api.GET("/api/strategies/{key}", { params: { path: { key: key.value } } });
  if (!res.data) {
    error.value = errorMessage(res.error);
    return;
  }
  detail.value = res.data;
  editing.value = false;
  await backtest();
}

async function backtest() {
  if (editing.value && draft.value) {
    const res = await api.POST("/api/strategies/preview", {
      params: { query: { years: years.value } },
      body: draft.value,
    });
    if (res.data) result.value = res.data;
    else error.value = errorMessage(res.error);
    return;
  }
  const res = await api.GET("/api/strategies/{key}/backtest", {
    params: { path: { key: key.value }, query: { years: years.value } },
  });
  if (res.data) result.value = res.data;
  else error.value = errorMessage(res.error);
}

function edit() {
  if (!detail.value) return;
  draft.value = structuredClone(detail.value.strategy);
  editing.value = true;
}

async function save() {
  if (!draft.value) return;
  busy.value = true;
  const res = creating.value
    ? await api.POST("/api/strategies", { body: draft.value })
    : await api.PUT("/api/strategies/{key}", {
        params: { path: { key: key.value } },
        body: draft.value,
      });
  busy.value = false;
  if (!res.data) {
    error.value = errorMessage(res.error);
    return;
  }
  if (creating.value) await router.push(`/strategies/${res.data.strategy.key}`);
  else {
    detail.value = res.data;
    editing.value = false;
    await backtest();
  }
}

async function remove() {
  busy.value = true;
  const res = await api.DELETE("/api/strategies/{key}", { params: { path: { key: key.value } } });
  busy.value = false;
  if (res.error) error.value = errorMessage(res.error);
  else await router.push("/strategies");
}

function percentInput(event: Event): number | null {
  const text = (event.target as HTMLInputElement).value;
  return text === "" ? null : Number(text) / 100;
}

function numberInput(event: Event): number | null {
  const text = (event.target as HTMLInputElement).value;
  return text === "" ? null : Number(text);
}

const confidence = computed(() => confidenceText(result.value?.confidence));

watch(() => route.fullPath, load, { immediate: true });
watch(years, backtest);
// Re-run the preview shortly after the last edit.
watch(
  draft,
  () => {
    if (!editing.value) return;
    clearTimeout(timer);
    timer = setTimeout(backtest, 600);
  },
  { deep: true },
);
onBeforeUnmount(() => clearTimeout(timer));
</script>

<template>
  <div class="space-y-4">
    <RouterLink to="/strategies" class="text-sm text-accent hover:underline">
      &larr; All strategies
    </RouterLink>
    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>

    <template v-if="strategy">
      <div class="flex flex-wrap items-center gap-3">
        <h1 class="text-xl font-semibold">{{ strategy.name || "New strategy" }}</h1>
        <span class="rounded px-1.5 py-0.5 text-xs" :class="STRENGTH[strategy.strength].tone">
          {{ STRENGTH[strategy.strength].label }}
        </span>
        <span v-if="strategy.builtin" class="text-xs text-ink-2">Predefined</span>
        <div class="ml-auto flex gap-2">
          <template v-if="!editing">
            <RouterLink
              v-if="strategy.builtin"
              :to="{ path: '/strategies/new', query: { from: strategy.key } }"
              class="btn"
            >
              Duplicate and edit
            </RouterLink>
            <template v-else>
              <AddAlert
                v-if="detail"
                :strategy-key="detail.strategy.key"
                :strategy-name="detail.strategy.name"
                origin="strategy"
                button-label="Alert if it fails"
              />
              <button class="btn" @click="edit">Edit</button>
              <button class="btn btn-danger" :disabled="busy" @click="remove">Delete</button>
            </template>
          </template>
          <template v-else>
            <button class="btn btn-primary" :disabled="busy || !draft?.name" @click="save">
              Save
            </button>
            <button
              v-if="!creating"
              class="btn"
              @click="
                editing = false;
                backtest();
              "
            >
              Cancel
            </button>
          </template>
        </div>
      </div>
      <p v-if="strategy.summary" class="text-ink">{{ strategy.summary }}</p>

      <div class="grid gap-4 lg:grid-cols-[1fr_24rem]">
        <div class="space-y-4">
          <section v-if="detail && !editing" class="card space-y-2 text-sm">
            <h2 class="font-semibold">How it works</h2>
            <ol class="list-decimal space-y-1 pl-5" data-testid="steps">
              <li v-for="(step, index) in detail.steps" :key="index">{{ step }}</li>
            </ol>
          </section>

          <section class="card space-y-3 text-sm">
            <div class="flex items-center gap-3">
              <h2 class="font-semibold">What would have happened</h2>
              <label class="flex items-center gap-1 text-ink-2">
                Last
                <select v-model.number="years" class="input w-20" aria-label="Years">
                  <option v-for="option in [1, 3, 5, 10]" :key="option" :value="option">
                    {{ option }}
                  </option>
                </select>
                years
              </label>
            </div>
            <template v-if="result">
              <p v-if="result.status === 'no_result'" class="text-ink-2" role="status">
                No result: {{ result.reason }}
              </p>
              <template v-else-if="result.metrics">
                <p class="text-xs text-ink-2">{{ result.start }} to {{ result.end }}</p>
                <dl class="grid grid-cols-4 gap-3" data-testid="metrics">
                  <div v-for="metric in [...METRICS, ...MORE_METRICS]" :key="metric.key">
                    <dt class="text-xs text-ink-2">
                      <HelpTip :label="metric.label" :definition="metric.definition" />
                    </dt>
                    <dd class="num">
                      {{ formatMetric(result.metrics[metric.key], metric.percent, metric.signed) }}
                    </dd>
                  </div>
                </dl>
                <div
                  v-if="result.confidence"
                  class="rounded bg-sunken p-2 text-xs"
                  data-testid="confidence"
                >
                  <HelpTip
                    label="Real, not luck"
                    definition="Deflated Sharpe ratio (Bailey and Lopez de Prado): the chance that the true return / risk is above zero, after allowing for skewed and fat-tailed returns and for how many strategy variants were backtested here. Above 95% is convincing; under 50% the result is as likely luck as skill."
                  />:
                  <b :class="confidence.tone">{{ confidence.text }}</b>
                  after {{ result.confidence.trials }} variants tried (one test alone:
                  {{ Math.round(result.confidence.probabilistic_sharpe * 100) }}%). The best of
                  {{ result.confidence.trials }} variants with no edge at all would show a return /
                  risk of about {{ result.confidence.luck_sharpe.toFixed(2) }}.
                </div>
                <dl v-if="result.relative" class="grid grid-cols-4 gap-3" data-testid="relative">
                  <div>
                    <dt class="text-xs text-ink-2">
                      <HelpTip
                        :label="`vs ${result.relative.benchmark} / year`"
                        definition="Yearly return minus the benchmark's over the same days (the benchmark is set in the investment policy on the Holdings page)."
                      />
                    </dt>
                    <dd class="num">
                      {{ formatPercent(result.relative.excess_annual_return) }}
                    </dd>
                  </div>
                  <div>
                    <dt class="text-xs text-ink-2">
                      <HelpTip
                        label="Beta"
                        definition="How much the strategy moved per 1% move of the benchmark."
                      />
                    </dt>
                    <dd class="num">{{ formatMetric(result.relative.beta, false) }}</dd>
                  </div>
                  <div>
                    <dt class="text-xs text-ink-2">
                      <HelpTip
                        label="Tracking error"
                        definition="Annualized volatility of the daily difference with the benchmark: how far it strays."
                      />
                    </dt>
                    <dd class="num">
                      {{ formatMetric(result.relative.tracking_error, true) }}
                    </dd>
                  </div>
                  <div>
                    <dt class="text-xs text-ink-2">
                      <HelpTip
                        label="Up / down capture"
                        definition="Average return on the benchmark's up days and down days, as a share of the benchmark's. Below 100% down capture means it fell less."
                      />
                    </dt>
                    <dd class="num">
                      {{ formatMetric(result.relative.up_capture, true) }} /
                      {{ formatMetric(result.relative.down_capture, true) }}
                    </dd>
                  </div>
                </dl>
                <StrategyChart :results="[result]" :keys="[result.key]" />
                <DrawdownChart v-if="result.drawdown.length" :points="result.drawdown" />
                <UncertaintyPanel v-if="result.uncertainty" :uncertainty="result.uncertainty" />
                <MonthlyReturns v-if="result.monthly.length" :monthly="result.monthly" />
                <p class="text-xs text-ink-2">
                  Starting weights:
                  {{
                    result.weights
                      .map((weight) => `${weight.symbol} ${(weight.weight * 100).toFixed(1)}%`)
                      .join(", ")
                  }}
                </p>
              </template>
              <ul v-if="result.excluded.length" class="list-disc pl-5 text-xs text-warn">
                <li v-for="reason in result.excluded" :key="reason">{{ reason }}</li>
              </ul>
            </template>
          </section>

          <IncubationPanel v-if="detail && !editing" :strategy-key="detail.strategy.key" />
          <SweepPanel :strategy="strategy" :years="years" @swept="backtest" />

          <section v-if="!editing" class="card space-y-2 text-sm">
            <h2 class="font-semibold">Evidence</h2>
            <p>{{ strategy.evidence || "No evidence noted for this strategy." }}</p>
            <ul v-if="strategy.references.length" class="list-disc pl-5 text-ink-2">
              <li v-for="reference in strategy.references" :key="reference">{{ reference }}</li>
            </ul>
          </section>
        </div>

        <section v-if="editing && draft" class="card space-y-3 text-sm" aria-label="Editor">
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Name</span>
            <input
              v-model="draft.name"
              class="input"
              aria-label="Name"
              @input="creating && draft && (draft.key = slugify(draft.name))"
            />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Key (in links)</span>
            <input v-model="draft.key" class="input" aria-label="Key" :disabled="!creating" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Summary</span>
            <input v-model="draft.summary" class="input" aria-label="Summary" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Assets</span>
            <select v-model="draft.universe" class="input" aria-label="Universe">
              <option value="holdings">My holdings at today's values</option>
              <option value="custom">A list of tickers</option>
              <option value="blend">A blend of other strategies</option>
            </select>
          </label>
          <label v-if="draft.universe === 'custom'" class="flex flex-col gap-1">
            <span class="text-ink-2">Tickers and weights in % (Yahoo tickers, CASH)</span>
            <input
              :value="formatAssets(draft.assets)"
              class="input"
              placeholder="SPY 60, TLT 30, CASH 10"
              aria-label="Tickers"
              @change="draft.assets = parseAssets(($event.target as HTMLInputElement).value)"
            />
          </label>
          <label v-if="draft.universe === 'blend'" class="flex flex-col gap-1">
            <span class="text-ink-2">Strategies (keys) and weights in %</span>
            <input
              :value="formatComponents(draft.components)"
              class="input"
              placeholder="calendar-rebalance 50, trend-filter-200 50"
              aria-label="Strategies"
              @change="
                draft.components = parseComponents(($event.target as HTMLInputElement).value)
              "
            />
          </label>
          <div class="grid grid-cols-2 gap-3">
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Weights</span>
              <select v-model="draft.weighting" class="input" aria-label="Weighting">
                <option v-for="(label, value) in WEIGHTING" :key="value" :value="value">
                  {{ label }}
                </option>
              </select>
            </label>
            <label
              v-if="draft.weighting === 'inverse_volatility' || draft.weighting === 'hrp'"
              class="flex flex-col gap-1"
            >
              <span class="text-ink-2">Risk window (days)</span>
              <input
                type="number"
                min="20"
                max="756"
                class="input"
                aria-label="Risk window"
                :value="draft.risk_window"
                @change="draft.risk_window = numberInput($event) ?? 252"
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Hold the best N by momentum (empty: all)</span>
              <input
                type="number"
                min="1"
                max="20"
                class="input"
                aria-label="Momentum top"
                :value="draft.momentum_top ?? ''"
                @change="draft.momentum_top = numberInput($event)"
              />
            </label>
            <label v-if="draft.momentum_top" class="flex flex-col gap-1">
              <span class="text-ink-2">Momentum window / skip (days)</span>
              <span class="flex gap-1">
                <input
                  type="number"
                  min="20"
                  max="504"
                  class="input w-1/2"
                  aria-label="Momentum window"
                  :value="draft.momentum_window"
                  @change="draft.momentum_window = numberInput($event) ?? 252"
                />
                <input
                  type="number"
                  min="0"
                  max="63"
                  class="input w-1/2"
                  aria-label="Momentum skip"
                  :value="draft.momentum_skip"
                  @change="draft.momentum_skip = numberInput($event) ?? 0"
                />
              </span>
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Volatility target (%, empty: none)</span>
              <input
                type="number"
                min="2"
                max="50"
                class="input"
                aria-label="Volatility target"
                :value="draft.target_volatility === null ? '' : draft.target_volatility * 100"
                @change="draft.target_volatility = percentInput($event)"
              />
            </label>
            <label v-if="draft.target_volatility" class="flex flex-col gap-1">
              <span class="text-ink-2">Volatility window (days)</span>
              <input
                type="number"
                min="20"
                max="504"
                class="input"
                aria-label="Volatility window"
                :value="draft.volatility_window"
                @change="draft.volatility_window = numberInput($event) ?? 63"
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Cap per asset (%)</span>
              <input
                type="number"
                min="1"
                max="100"
                class="input"
                aria-label="Cap per asset"
                :value="draft.position_cap === null ? '' : draft.position_cap * 100"
                @change="draft.position_cap = percentInput($event)"
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Rebalance</span>
              <select v-model="draft.rebalance" class="input" aria-label="Rebalance">
                <option value="never">Never</option>
                <option value="calendar">On a calendar</option>
                <option value="band">Past a band</option>
              </select>
            </label>
            <label v-if="draft.rebalance === 'calendar'" class="col-span-2 flex flex-col gap-1">
              <span class="text-ink-2">Months (1-12)</span>
              <input
                :value="draft.rebalance_months.join(', ')"
                class="input"
                aria-label="Months"
                @change="
                  draft.rebalance_months = parseHorizons(
                    ($event.target as HTMLInputElement).value,
                  ).filter((month) => month <= 12)
                "
              />
            </label>
            <label v-if="draft.rebalance === 'band'" class="flex flex-col gap-1">
              <span class="text-ink-2">Band (points)</span>
              <input
                type="number"
                min="1"
                class="input"
                aria-label="Band"
                :value="draft.band * 100"
                @change="draft.band = percentInput($event) ?? 0.05"
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Trend filter (days, empty for none)</span>
              <input
                type="number"
                min="20"
                max="400"
                class="input"
                aria-label="Trend filter"
                :value="draft.trend_window ?? ''"
                @change="
                  draft.trend_window =
                    ($event.target as HTMLInputElement).value === ''
                      ? null
                      : Number(($event.target as HTMLInputElement).value)
                "
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Cost per trade (%)</span>
              <input
                type="number"
                step="0.1"
                min="0"
                class="input"
                aria-label="Cost per trade"
                :value="+(draft.cost_rate * 100).toFixed(3)"
                @change="draft.cost_rate = percentInput($event) ?? 0"
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Evidence</span>
              <select v-model="draft.strength" class="input" aria-label="Strength">
                <option v-for="(info, value) in STRENGTH" :key="value" :value="value">
                  {{ info.label }}
                </option>
              </select>
            </label>
          </div>
          <fieldset class="grid grid-cols-2 gap-3 rounded border border-line p-2">
            <legend class="px-1 text-ink-2">Failure rule for the live track</legend>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Max. drawdown (%, empty: simulated)</span>
              <input
                type="number"
                min="1"
                max="100"
                class="input"
                aria-label="Failure drawdown"
                :value="draft.failure_drawdown === null ? '' : draft.failure_drawdown * 100"
                @change="draft.failure_drawdown = percentInput($event)"
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Behind the benchmark (%, empty: none)</span>
              <input
                type="number"
                min="1"
                max="100"
                class="input"
                aria-label="Failure lag"
                :value="draft.failure_lag === null ? '' : draft.failure_lag * 100"
                @change="draft.failure_lag = percentInput($event)"
              />
            </label>
          </fieldset>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Why this strategy (evidence)</span>
            <textarea v-model="draft.evidence" rows="3" class="input" aria-label="Evidence" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">References (one per line)</span>
            <textarea
              :value="draft.references.join('\n')"
              rows="2"
              class="input"
              aria-label="References"
              @change="
                draft.references = ($event.target as HTMLTextAreaElement).value
                  .split('\n')
                  .map((line) => line.trim())
                  .filter(Boolean)
              "
            />
          </label>
        </section>

        <section v-else class="card space-y-2 text-sm">
          <h2 class="font-semibold">Parameters</h2>
          <dl class="grid grid-cols-2 gap-x-3 gap-y-1">
            <dt class="text-ink-2">Assets</dt>
            <dd>
              {{
                strategy.universe === "holdings"
                  ? "My holdings"
                  : strategy.universe === "blend"
                    ? formatComponents(strategy.components)
                    : formatAssets(strategy.assets)
              }}
            </dd>
            <dt class="text-ink-2">Weights</dt>
            <dd>
              {{ WEIGHTING[strategy.weighting] }}
              <template
                v-if="strategy.weighting === 'inverse_volatility' || strategy.weighting === 'hrp'"
              >
                ({{ strategy.risk_window }} days)
              </template>
            </dd>
            <dt class="text-ink-2">Momentum</dt>
            <dd>
              {{
                strategy.momentum_top
                  ? `Best ${strategy.momentum_top} over ${strategy.momentum_window} days`
                  : "None"
              }}
            </dd>
            <dt class="text-ink-2">Volatility target</dt>
            <dd>
              {{
                strategy.target_volatility
                  ? `${strategy.target_volatility * 100}% (${strategy.volatility_window} days)`
                  : "None"
              }}
            </dd>
            <dt class="text-ink-2">Cap per asset</dt>
            <dd>{{ strategy.position_cap ? `${strategy.position_cap * 100}%` : "None" }}</dd>
            <dt class="text-ink-2">Rebalance</dt>
            <dd>
              {{ strategy.rebalance }}
              <template v-if="strategy.rebalance === 'calendar'">
                (months {{ strategy.rebalance_months.join(", ") }})
              </template>
              <template v-if="strategy.rebalance === 'band'">
                ({{ strategy.band * 100 }} points)
              </template>
            </dd>
            <dt class="text-ink-2">Trend filter</dt>
            <dd>{{ strategy.trend_window ? `${strategy.trend_window} days` : "None" }}</dd>
            <dt class="text-ink-2">Cost per trade</dt>
            <dd>{{ +(strategy.cost_rate * 100).toFixed(3) }}%</dd>
            <dt class="text-ink-2">Fails live past</dt>
            <dd>
              {{
                strategy.failure_drawdown
                  ? `${strategy.failure_drawdown * 100}% drawdown`
                  : "Simulated drawdown"
              }}{{ strategy.failure_lag ? `, ${strategy.failure_lag * 100}% behind` : "" }}
            </dd>
          </dl>
        </section>
      </div>
    </template>
  </div>
</template>
