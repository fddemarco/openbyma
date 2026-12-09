<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import HelpTip from "@/components/HelpTip.vue";
import StrategyChart from "@/components/StrategyChart.vue";
import {
  api,
  errorMessage,
  type InvestmentStrategy,
  type StrategyBacktest,
  type StrategyDetail,
} from "@/lib/api/client";
import { parseHorizons } from "@/lib/summary";
import {
  METRICS,
  STRENGTH,
  blankStrategy,
  duplicate,
  formatAssets,
  formatMetric,
  parseAssets,
  slugify,
} from "@/lib/strategies";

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
    <RouterLink to="/strategies" class="text-sm text-indigo-700 hover:underline">
      &larr; All strategies
    </RouterLink>
    <p v-if="error" class="card text-sm text-red-600">{{ error }}</p>

    <template v-if="strategy">
      <div class="flex flex-wrap items-center gap-3">
        <h1 class="text-xl font-semibold">{{ strategy.name || "New strategy" }}</h1>
        <span class="rounded px-1.5 py-0.5 text-xs" :class="STRENGTH[strategy.strength].tone">
          {{ STRENGTH[strategy.strength].label }}
        </span>
        <span v-if="strategy.builtin" class="text-xs text-slate-500">Predefined</span>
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
      <p v-if="strategy.summary" class="text-slate-700">{{ strategy.summary }}</p>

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
              <label class="flex items-center gap-1 text-slate-600">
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
              <p v-if="result.status === 'no_result'" class="text-slate-600" role="status">
                No result: {{ result.reason }}
              </p>
              <template v-else-if="result.metrics">
                <p class="text-xs text-slate-500">{{ result.start }} to {{ result.end }}</p>
                <dl class="grid grid-cols-4 gap-3">
                  <div v-for="metric in METRICS" :key="metric.key">
                    <dt class="text-xs text-slate-500">
                      <HelpTip :label="metric.label" :definition="metric.definition" />
                    </dt>
                    <dd class="font-mono">
                      {{ formatMetric(result.metrics[metric.key], metric.percent, metric.signed) }}
                    </dd>
                  </div>
                </dl>
                <StrategyChart :results="[result]" :keys="[result.key]" />
                <p class="text-xs text-slate-600">
                  Starting weights:
                  {{
                    result.weights
                      .map((weight) => `${weight.symbol} ${(weight.weight * 100).toFixed(1)}%`)
                      .join(", ")
                  }}
                </p>
              </template>
              <ul v-if="result.excluded.length" class="list-disc pl-5 text-xs text-amber-700">
                <li v-for="reason in result.excluded" :key="reason">{{ reason }}</li>
              </ul>
            </template>
          </section>

          <section v-if="!editing" class="card space-y-2 text-sm">
            <h2 class="font-semibold">Evidence</h2>
            <p>{{ strategy.evidence || "No evidence noted for this strategy." }}</p>
            <ul v-if="strategy.references.length" class="list-disc pl-5 text-slate-600">
              <li v-for="reference in strategy.references" :key="reference">{{ reference }}</li>
            </ul>
          </section>
        </div>

        <section v-if="editing && draft" class="card space-y-3 text-sm" aria-label="Editor">
          <label class="flex flex-col gap-1">
            <span class="text-slate-600">Name</span>
            <input
              v-model="draft.name"
              class="input"
              aria-label="Name"
              @input="creating && draft && (draft.key = slugify(draft.name))"
            />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-slate-600">Key (in links)</span>
            <input v-model="draft.key" class="input" aria-label="Key" :disabled="!creating" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-slate-600">Summary</span>
            <input v-model="draft.summary" class="input" aria-label="Summary" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-slate-600">Assets</span>
            <select v-model="draft.universe" class="input" aria-label="Universe">
              <option value="holdings">My holdings at today's values</option>
              <option value="custom">A list of tickers</option>
            </select>
          </label>
          <label v-if="draft.universe === 'custom'" class="flex flex-col gap-1">
            <span class="text-slate-600">Tickers and weights in % (Yahoo tickers, CASH)</span>
            <input
              :value="formatAssets(draft.assets)"
              class="input"
              placeholder="SPY 60, TLT 30, CASH 10"
              aria-label="Tickers"
              @change="draft.assets = parseAssets(($event.target as HTMLInputElement).value)"
            />
          </label>
          <label class="flex items-center gap-2">
            <input v-model="draft.equal_weight" type="checkbox" /> Equal weights (1/N)
          </label>
          <div class="grid grid-cols-2 gap-3">
            <label class="flex flex-col gap-1">
              <span class="text-slate-600">Cap per asset (%)</span>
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
              <span class="text-slate-600">Rebalance</span>
              <select v-model="draft.rebalance" class="input" aria-label="Rebalance">
                <option value="never">Never</option>
                <option value="calendar">On a calendar</option>
                <option value="band">Past a band</option>
              </select>
            </label>
            <label v-if="draft.rebalance === 'calendar'" class="col-span-2 flex flex-col gap-1">
              <span class="text-slate-600">Months (1-12)</span>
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
              <span class="text-slate-600">Band (points)</span>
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
              <span class="text-slate-600">Trend filter (days, empty for none)</span>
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
              <span class="text-slate-600">Cost per trade (%)</span>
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
              <span class="text-slate-600">Evidence</span>
              <select v-model="draft.strength" class="input" aria-label="Strength">
                <option v-for="(info, value) in STRENGTH" :key="value" :value="value">
                  {{ info.label }}
                </option>
              </select>
            </label>
          </div>
          <label class="flex flex-col gap-1">
            <span class="text-slate-600">Why this strategy (evidence)</span>
            <textarea v-model="draft.evidence" rows="3" class="input" aria-label="Evidence" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-slate-600">References (one per line)</span>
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
            <dt class="text-slate-500">Assets</dt>
            <dd>
              {{ strategy.universe === "holdings" ? "My holdings" : formatAssets(strategy.assets) }}
            </dd>
            <dt class="text-slate-500">Equal weights</dt>
            <dd>{{ strategy.equal_weight ? "Yes" : "No" }}</dd>
            <dt class="text-slate-500">Cap per asset</dt>
            <dd>{{ strategy.position_cap ? `${strategy.position_cap * 100}%` : "None" }}</dd>
            <dt class="text-slate-500">Rebalance</dt>
            <dd>
              {{ strategy.rebalance }}
              <template v-if="strategy.rebalance === 'calendar'">
                (months {{ strategy.rebalance_months.join(", ") }})
              </template>
              <template v-if="strategy.rebalance === 'band'">
                ({{ strategy.band * 100 }} points)
              </template>
            </dd>
            <dt class="text-slate-500">Trend filter</dt>
            <dd>{{ strategy.trend_window ? `${strategy.trend_window} days` : "None" }}</dd>
            <dt class="text-slate-500">Cost per trade</dt>
            <dd>{{ +(strategy.cost_rate * 100).toFixed(3) }}%</dd>
          </dl>
        </section>
      </div>
    </template>
  </div>
</template>
