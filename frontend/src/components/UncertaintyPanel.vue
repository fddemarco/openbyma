<script setup lang="ts">
import HelpTip from "@/components/HelpTip.vue";
import type { BacktestUncertainty, Band } from "@/lib/api/client";
import { formatMetric } from "@/lib/strategies";

/** Bootstrap ranges: how differently the same rules could have turned out by luck. */
defineProps<{ uncertainty: BacktestUncertainty }>();

const ROWS: {
  key: "annual_return" | "sharpe" | "max_drawdown";
  label: string;
  percent: boolean;
}[] = [
  { key: "max_drawdown", label: "Max. drawdown", percent: true },
  { key: "annual_return", label: "Per year", percent: true },
  { key: "sharpe", label: "Return / risk", percent: false },
];

function text(band: Band, percent: boolean): string {
  return `${formatMetric(band.low, percent, percent)} to ${formatMetric(band.high, percent, percent)}`;
}
</script>

<template>
  <div class="space-y-2" data-testid="uncertainty">
    <h3 class="font-semibold">
      <HelpTip
        label="Range by luck of the draw"
        :definition="`The strategy's own daily returns reshuffled in blocks of about ${uncertainty.block_days} days, ${uncertainty.paths} times (stationary bootstrap). 90% of the reshuffled histories fall inside each range.`"
      />
    </h3>
    <dl class="grid grid-cols-3 gap-3">
      <div v-for="row in ROWS" :key="row.key">
        <dt class="text-xs text-slate-500">{{ row.label }}</dt>
        <dd class="font-mono">{{ text(uncertainty[row.key], row.percent) }}</dd>
      </div>
    </dl>
    <p class="text-xs text-slate-600">
      Chance of a fall from a high within {{ uncertainty.horizon_years }} years:
      <span v-for="(odds, index) in uncertainty.drawdown_odds" :key="odds.threshold">
        {{ Math.round(odds.threshold * 100) }}% or more:
        <b>{{ Math.round(odds.probability * 100) }}%</b
        >{{ index < uncertainty.drawdown_odds.length - 1 ? "; " : "." }}
      </span>
    </p>
    <p v-if="uncertainty.note" class="text-xs text-amber-700">{{ uncertainty.note }}</p>
  </div>
</template>
