<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import HelpTip from "@/components/HelpTip.vue";
import { api, errorMessage, type Incubation } from "@/lib/api/client";
import { formatPercent } from "@/lib/strategies";

/** The live track since the strategy's rules were saved, against its failure rule. */
const props = defineProps<{ strategyKey: string }>();

const STATUS: Record<Incubation["status"], { label: string; tone: string }> = {
  not_tracked: { label: "Not tracked", tone: "bg-slate-100 text-slate-700" },
  waiting: { label: "Waiting for prices", tone: "bg-slate-100 text-slate-700" },
  on_track: { label: "On track", tone: "bg-emerald-100 text-emerald-800" },
  failed: { label: "Failure rule broken", tone: "bg-red-100 text-red-800" },
};

const found = ref<Incubation | null>(null);
const error = ref<string | null>(null);

async function load() {
  const res = await api.GET("/api/strategies/{key}/incubation", {
    params: { path: { key: props.strategyKey } },
  });
  if (res.data) found.value = res.data;
  else error.value = errorMessage(res.error);
}

onMounted(load);
watch(() => props.strategyKey, load);
</script>

<template>
  <section class="card space-y-2 text-sm" data-testid="incubation">
    <div class="flex items-center gap-2">
      <h2 class="font-semibold">
        <HelpTip
          label="Live track (incubation)"
          definition="A backtest is chosen after seeing the past, so only the days after you saved the rules test them honestly. The strategy is paper-traded from that day and judged against a failure rule set in advance."
        />
      </h2>
      <span
        v-if="found"
        class="rounded-full px-2 py-0.5 text-xs font-medium"
        :class="STATUS[found.status].tone"
      >
        {{ STATUS[found.status].label }}
      </span>
    </div>
    <p v-if="error" class="text-red-600">{{ error }}</p>
    <template v-if="found">
      <p v-if="found.reason" class="text-slate-600">{{ found.reason }}</p>
      <dl v-if="found.live_return !== null" class="grid grid-cols-3 gap-3">
        <div>
          <dt class="text-xs text-slate-500">Since {{ found.started_on }}</dt>
          <dd class="font-mono">{{ formatPercent(found.live_return) }}</dd>
        </div>
        <div>
          <dt class="text-xs text-slate-500">Max. drawdown</dt>
          <dd class="font-mono">{{ formatPercent(found.live_max_drawdown, false) }}</dd>
        </div>
        <div>
          <dt class="text-xs text-slate-500">vs {{ found.benchmark }}</dt>
          <dd class="font-mono">{{ formatPercent(found.excess_return) }}</dd>
        </div>
      </dl>
      <p v-if="found.started_on" class="text-xs text-slate-600">
        <template v-if="found.drawdown_limit !== null">
          Fails past a {{ formatPercent(found.drawdown_limit, false) }} fall from a high ({{
            found.drawdown_limit_source === "yours"
              ? "your limit"
              : "95th percentile of simulated drawdowns over the same number of days"
          }})</template
        >
        <template v-else>
          Fails past your drawdown limit, or the 95th percentile of simulated drawdowns once prices
          arrive</template
        ><template v-if="found.lag_limit !== null">
          or {{ formatPercent(found.lag_limit, false) }} behind {{ found.benchmark }}</template
        >. {{ found.days }} trading days so far.
      </p>
      <ul v-if="found.breaches.length" class="list-disc pl-5 text-red-700">
        <li v-for="breach in found.breaches" :key="breach">{{ breach }}</li>
      </ul>
    </template>
  </section>
</template>
