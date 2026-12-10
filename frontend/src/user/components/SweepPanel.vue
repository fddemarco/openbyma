<script setup lang="ts">
import { computed, ref, watch } from "vue";
import HelpTip from "@/components/HelpTip.vue";
import VegaChart from "@/components/VegaChart.vue";
import {
  api,
  errorMessage,
  type GridResult,
  type InvestmentStrategy,
  type StartResult,
  type SweepParameter,
  type SweepResult,
} from "@/user/api/client";
import {
  PARAMETERS,
  formatMetric,
  formatParameter,
  gridSpec,
  sweepable,
} from "@/user/lib/strategies";
import { activeTheme, chartPalette } from "@/lib/theme";

/** Replays the strategy with one rule set to each value of a grid, two rules over a small
 * grid of both, or the same rules from each start year. */
const props = defineProps<{ strategy: InvestmentStrategy; years: number }>();
const emit = defineEmits<{ swept: [] }>();

type Mode = "one" | "two" | "start";
const MODES: { key: Mode; label: string }[] = [
  { key: "one", label: "One rule" },
  { key: "two", label: "Two rules" },
  { key: "start", label: "Start year" },
];

const choices = computed(() => sweepable(props.strategy));
const modes = computed(() =>
  MODES.filter(
    (mode) =>
      mode.key === "start" ||
      (mode.key === "one" && choices.value.length > 0) ||
      (mode.key === "two" && choices.value.length > 1),
  ),
);
const mode = ref<Mode>("one");
const parameter = ref<SweepParameter | null>(null);
const columns = ref<SweepParameter | null>(null);
const result = ref<SweepResult | null>(null);
const grid = ref<GridResult | null>(null);
const starts = ref<StartResult | null>(null);
const busy = ref(false);
const error = ref<string | null>(null);

watch(
  choices,
  (found) => {
    if (!parameter.value || !found.includes(parameter.value)) parameter.value = found[0] ?? null;
    if (!columns.value || !found.includes(columns.value) || columns.value === parameter.value)
      columns.value = found.find((choice) => choice !== parameter.value) ?? null;
    if (!modes.value.some((item) => item.key === mode.value)) mode.value = "start";
  },
  { immediate: true },
);

const best = computed(() =>
  Math.max(0.01, ...(result.value?.points.map((point) => Math.abs(point.sharpe ?? 0)) ?? [])),
);
const spec = computed(() =>
  grid.value ? gridSpec(grid.value, chartPalette(activeTheme.value)) : null,
);
const ready = computed(
  () =>
    mode.value === "start" ||
    (mode.value === "one" && parameter.value !== null) ||
    (mode.value === "two" &&
      parameter.value !== null &&
      columns.value !== null &&
      parameter.value !== columns.value),
);

async function run() {
  if (!ready.value) return;
  busy.value = true;
  error.value = null;
  const query = { params: { query: { years: props.years } } };
  if (mode.value === "one" && parameter.value) {
    const res = await api.POST("/api/strategies/sweep", {
      ...query,
      body: { strategy: props.strategy, parameter: parameter.value },
    });
    if (res.data) result.value = res.data;
    else error.value = errorMessage(res.error);
  } else if (mode.value === "two" && parameter.value && columns.value) {
    const res = await api.POST("/api/strategies/sweep-grid", {
      ...query,
      body: { strategy: props.strategy, rows: parameter.value, columns: columns.value },
    });
    if (res.data) grid.value = res.data;
    else error.value = errorMessage(res.error);
  } else {
    const res = await api.POST("/api/strategies/sweep-start", {
      ...query,
      body: { strategy: props.strategy },
    });
    if (res.data) starts.value = res.data;
    else error.value = errorMessage(res.error);
  }
  busy.value = false;
  if (!error.value && mode.value !== "start") emit("swept");
}
</script>

<template>
  <section class="card space-y-3 text-sm" data-testid="sweep">
    <h2 class="font-semibold">
      <HelpTip
        label="Robustness sweep"
        definition="Replays the strategy with one rule set to each value of a grid, two rules over a 5 x 5 grid around their chosen values, or the same rules from each start year. A rule that only works at the exact chosen number, or a result that only holds from one start year, is probably fitted to the past. Every rule value tried counts as a variant, which lowers the luck-adjusted Sharpe; start years change no rule and don't count."
      />
    </h2>
    <div class="flex gap-1" role="tablist" aria-label="What to vary">
      <button
        v-for="item in modes"
        :key="item.key"
        role="tab"
        :aria-selected="mode === item.key"
        :class="['btn px-2 py-0.5 text-xs', mode === item.key ? 'btn-primary' : '']"
        @click="mode = item.key"
      >
        {{ item.label }}
      </button>
    </div>
    <p v-if="!choices.length" class="text-ink-2">
      This strategy has no numeric rule to vary (trend filter, band, cap, momentum, volatility
      target or risk window); only the start year can change.
    </p>
    <div class="flex flex-wrap items-center gap-2">
      <select
        v-if="mode !== 'start'"
        v-model="parameter"
        class="input w-56"
        :aria-label="mode === 'two' ? 'Rule in the rows' : 'Rule to vary'"
      >
        <option v-for="choice in choices" :key="choice" :value="choice">
          {{ PARAMETERS[choice].label }}
        </option>
      </select>
      <template v-if="mode === 'two'">
        <span class="text-ink-2">&times;</span>
        <select v-model="columns" class="input w-56" aria-label="Rule in the columns">
          <option
            v-for="choice in choices"
            :key="choice"
            :value="choice"
            :disabled="choice === parameter"
          >
            {{ PARAMETERS[choice].label }}
          </option>
        </select>
      </template>
      <span v-if="mode === 'start'" class="text-ink-2"
        >From the first of January of each of the last {{ years }} years to today.</span
      >
      <button class="btn" :disabled="busy || !ready" @click="run">
        <template v-if="busy">Replaying&hellip;</template><template v-else>Run sweep</template>
      </button>
    </div>
    <p v-if="error" class="text-danger">{{ error }}</p>

    <template v-if="mode === 'one' && result">
      <p :class="result.fragile ? 'text-warn' : 'text-ink'">{{ result.verdict }}</p>
      <table class="table">
        <thead>
          <tr>
            <th>{{ PARAMETERS[result.parameter].label }}</th>
            <th class="text-right">Max. drawdown</th>
            <th class="text-right">Per year</th>
            <th>Return / risk</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="point in result.points"
            :key="point.value"
            :class="{ 'font-semibold': point.chosen }"
          >
            <td>
              {{ formatParameter(result.parameter, point.value) }}
              <span v-if="point.chosen" class="text-xs text-ink-2">(chosen)</span>
            </td>
            <template v-if="point.status === 'ok'">
              <td class="text-right num">{{ formatMetric(point.max_drawdown, true) }}</td>
              <td class="text-right num">
                {{ formatMetric(point.annual_return, true, true) }}
              </td>
              <td>
                <div class="flex items-center gap-2">
                  <span class="w-10 text-right num">{{ formatMetric(point.sharpe, false) }}</span>
                  <span
                    class="inline-block h-2 rounded"
                    :class="(point.sharpe ?? 0) >= 0 ? 'bg-accent' : 'bg-loss-mark'"
                    :style="{ width: `${(Math.abs(point.sharpe ?? 0) / best) * 8}rem` }"
                  />
                </div>
              </td>
            </template>
            <td v-else colspan="3" class="text-ink-2">No result: {{ point.reason }}</td>
          </tr>
        </tbody>
      </table>
    </template>

    <template v-if="mode === 'two' && grid && spec">
      <p :class="grid.fragile ? 'text-warn' : 'text-ink'" data-testid="grid-verdict">
        {{ grid.verdict }}
      </p>
      <VegaChart
        :spec="spec"
        :height="200"
        :label="`Return / risk for ${PARAMETERS[grid.rows].label} by ${PARAMETERS[grid.columns].label}; the chosen pair is outlined`"
      />
      <p class="text-xs text-ink-2">
        Each cell is the return / risk (Sharpe) of the strategy with that pair of values; the
        outlined cell is the chosen pair. Hover a cell for its yearly return and max. drawdown.
      </p>
    </template>

    <template v-if="mode === 'start' && starts">
      <p data-testid="start-verdict">{{ starts.verdict }}</p>
      <table class="table">
        <thead>
          <tr>
            <th>Start</th>
            <th class="text-right">Max. drawdown</th>
            <th class="text-right">Per year</th>
            <th class="text-right">Return / risk</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="point in starts.points" :key="point.start">
            <td>{{ point.start }}</td>
            <template v-if="point.status === 'ok'">
              <td class="text-right num">{{ formatMetric(point.max_drawdown, true) }}</td>
              <td class="text-right num">
                {{ formatMetric(point.annual_return, true, true) }}
              </td>
              <td class="text-right num">{{ formatMetric(point.sharpe, false) }}</td>
            </template>
            <td v-else colspan="3" class="text-ink-2">No result: {{ point.reason }}</td>
          </tr>
        </tbody>
      </table>
    </template>
  </section>
</template>
