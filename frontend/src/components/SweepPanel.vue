<script setup lang="ts">
import { computed, ref, watch } from "vue";
import HelpTip from "@/components/HelpTip.vue";
import {
  api,
  errorMessage,
  type InvestmentStrategy,
  type SweepParameter,
  type SweepResult,
} from "@/lib/api/client";
import { PARAMETERS, formatMetric, formatParameter, sweepable } from "@/lib/strategies";

/** Replays the strategy with one rule set to each value of a grid. */
const props = defineProps<{ strategy: InvestmentStrategy; years: number }>();
const emit = defineEmits<{ swept: [] }>();

const choices = computed(() => sweepable(props.strategy));
const parameter = ref<SweepParameter | null>(null);
const result = ref<SweepResult | null>(null);
const busy = ref(false);
const error = ref<string | null>(null);

watch(
  choices,
  (found) => {
    if (!parameter.value || !found.includes(parameter.value)) parameter.value = found[0] ?? null;
  },
  { immediate: true },
);

const best = computed(() =>
  Math.max(0.01, ...(result.value?.points.map((point) => Math.abs(point.sharpe ?? 0)) ?? [])),
);

async function run() {
  if (!parameter.value) return;
  busy.value = true;
  error.value = null;
  const res = await api.POST("/api/strategies/sweep", {
    params: { query: { years: props.years } },
    body: { strategy: props.strategy, parameter: parameter.value },
  });
  busy.value = false;
  if (res.data) {
    result.value = res.data;
    emit("swept");
  } else error.value = errorMessage(res.error);
}
</script>

<template>
  <section class="card space-y-3 text-sm" data-testid="sweep">
    <h2 class="font-semibold">
      <HelpTip
        label="Robustness sweep"
        definition="Replays the strategy with one rule set to each value of a grid. A rule that only works at the exact chosen number is probably fitted to the past. Every value counts as a variant tried, which lowers the luck-adjusted Sharpe."
      />
    </h2>
    <p v-if="!choices.length" class="text-slate-600">
      This strategy has no numeric rule to vary (trend filter, band, cap, momentum, volatility
      target or risk window).
    </p>
    <div v-else class="flex items-center gap-2">
      <select v-model="parameter" class="input w-56" aria-label="Rule to vary">
        <option v-for="choice in choices" :key="choice" :value="choice">
          {{ PARAMETERS[choice].label }}
        </option>
      </select>
      <button class="btn" :disabled="busy" @click="run">
        <template v-if="busy">Replaying&hellip;</template><template v-else>Run sweep</template>
      </button>
    </div>
    <p v-if="error" class="text-red-600">{{ error }}</p>
    <template v-if="result">
      <p :class="result.fragile ? 'text-amber-700' : 'text-slate-700'">{{ result.verdict }}</p>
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
              <span v-if="point.chosen" class="text-xs text-slate-500">(chosen)</span>
            </td>
            <template v-if="point.status === 'ok'">
              <td class="text-right font-mono">{{ formatMetric(point.max_drawdown, true) }}</td>
              <td class="text-right font-mono">
                {{ formatMetric(point.annual_return, true, true) }}
              </td>
              <td>
                <div class="flex items-center gap-2">
                  <span class="w-10 text-right font-mono">{{
                    formatMetric(point.sharpe, false)
                  }}</span>
                  <span
                    class="inline-block h-2 rounded"
                    :class="(point.sharpe ?? 0) >= 0 ? 'bg-sky-500' : 'bg-red-400'"
                    :style="{ width: `${(Math.abs(point.sharpe ?? 0) / best) * 8}rem` }"
                  />
                </div>
              </td>
            </template>
            <td v-else colspan="3" class="text-slate-500">No result: {{ point.reason }}</td>
          </tr>
        </tbody>
      </table>
    </template>
  </section>
</template>
