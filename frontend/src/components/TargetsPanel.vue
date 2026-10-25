<script setup lang="ts">
import { computed } from "vue";
import type { TargetMethod, TargetSet } from "@/lib/api/client";
import { formatPct } from "@/lib/calendar";
import { formatValue } from "@/lib/indicators";
import { CONFIDENCES, METHODS, hitRate } from "@/lib/targets";

const props = defineProps<{
  targets: TargetSet | null;
  error: string | null;
  method: TargetMethod;
  confidence: number;
  asOf: string;
  firstDate: string | null;
  lastDate: string | null;
}>();
const emit = defineEmits<{
  change: [value: { method?: TargetMethod; confidence?: number; asOf?: string }];
}>();

const hits = computed(() => (props.targets ? hitRate(props.targets) : null));
const methodEntries = Object.entries(METHODS) as [TargetMethod, (typeof METHODS)[TargetMethod]][];
</script>

<template>
  <section class="card space-y-3 text-sm" aria-labelledby="targets-title">
    <div class="flex flex-wrap items-end gap-3">
      <h2 id="targets-title" class="mr-auto font-semibold">Buy and sell targets</h2>
      <label class="flex flex-col gap-0.5">
        <span class="text-xs text-slate-500">Method</span>
        <select
          class="input w-40"
          :value="method"
          @change="
            emit('change', { method: ($event.target as HTMLSelectElement).value as TargetMethod })
          "
        >
          <option v-for="[id, entry] in methodEntries" :key="id" :value="id">
            {{ entry.label }}
          </option>
        </select>
      </label>
      <label class="flex flex-col gap-0.5">
        <span class="text-xs text-slate-500">Confidence</span>
        <select
          class="input w-24"
          :value="confidence"
          @change="
            emit('change', { confidence: Number(($event.target as HTMLSelectElement).value) })
          "
        >
          <option v-for="level in CONFIDENCES" :key="level" :value="level">
            {{ Math.round(level * 100) }}%
          </option>
        </select>
      </label>
      <label class="flex flex-col gap-0.5">
        <span class="text-xs text-slate-500">Analysis date</span>
        <input
          type="date"
          class="input w-40"
          :value="asOf"
          :min="firstDate ?? undefined"
          :max="lastDate ?? undefined"
          @change="emit('change', { asOf: ($event.target as HTMLInputElement).value })"
        />
      </label>
    </div>
    <p class="text-xs text-slate-500">{{ METHODS[method].description }}</p>

    <p v-if="error" class="text-red-600">{{ error }}</p>
    <template v-else-if="targets">
      <p class="text-xs text-slate-600">
        From the close of {{ targets.as_of }} ({{ formatValue(targets.close) }})
        <template v-if="targets.daily_volatility !== null">
          · daily σ {{ formatValue(targets.daily_volatility, { percent: true }) }} from
          <code>{{ targets.volatility_source }}</code>
        </template>
        · {{ Math.round(targets.confidence * 100) }}% of outcomes are expected inside the interval.
      </p>
      <p v-if="!targets.targets.length" class="text-slate-500">
        Not enough history for this method on {{ targets.as_of }}.
      </p>
      <div v-else class="overflow-x-auto">
        <table class="table whitespace-nowrap">
          <thead>
            <tr>
              <th>Horizon</th>
              <th>Date</th>
              <th class="text-right">Buy at</th>
              <th class="text-right">Expected</th>
              <th class="text-right">Sell at</th>
              <th v-if="hits?.known" class="text-right">Realized</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="target in targets.targets" :key="target.horizon">
              <td>{{ target.horizon }} bars</td>
              <td>{{ target.target_date }}</td>
              <td class="text-right font-mono">
                {{ formatValue(target.buy) }}
                <span class="text-xs text-slate-500">{{ formatPct(target.buy_pct) }}</span>
              </td>
              <td class="text-right font-mono">{{ formatValue(target.expected) }}</td>
              <td class="text-right font-mono">
                {{ formatValue(target.sell) }}
                <span class="text-xs text-slate-500">{{ formatPct(target.sell_pct) }}</span>
              </td>
              <td v-if="hits?.known" class="text-right font-mono">
                <template v-if="target.realized_close !== null">
                  {{ formatValue(target.realized_close) }}
                  <span
                    :title="target.within ? 'Inside the interval' : 'Outside the interval'"
                    :aria-label="target.within ? 'inside the interval' : 'outside the interval'"
                    >{{ target.within ? "✓ inside" : "✕ outside" }}</span
                  >
                </template>
                <template v-else>—</template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="hits?.known" class="text-xs text-slate-600">
        {{ hits.hits }} of {{ hits.known }} realized closes stayed inside the interval.
      </p>
      <p class="text-xs text-slate-500">
        Statistical ranges from past behaviour, not advice. Horizons count traded bars; dates assume
        one per weekday.
      </p>
    </template>
  </section>
</template>
