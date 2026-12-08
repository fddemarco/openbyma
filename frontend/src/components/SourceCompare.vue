<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";
import CompareChart from "@/components/CompareChart.vue";
import HelpTip from "@/components/HelpTip.vue";
import { api, type Comparison } from "@/lib/api/client";
import { COMPARE_MODES, seriesFor, type CompareMode } from "@/lib/spreads";

// Shown on a ticker page when the ticker is a mapped CEDEAR; hidden otherwise.
const props = defineProps<{ symbol: string }>();
const mode = defineModel<CompareMode>("mode", { default: "both" });

const comparison = ref<Comparison | null>(null);
const shown = computed(() => seriesFor(mode.value, comparison.value?.series ?? []));
const missing = computed(() => !shown.value.length);

async function load() {
  comparison.value = null;
  const res = await api.GET("/api/cedears/compare/{byma_symbol}", {
    params: { path: { byma_symbol: props.symbol }, query: { days: 365 } },
  });
  comparison.value = res.data ?? null;
}

onMounted(load);
watch(() => props.symbol, load);
</script>

<template>
  <section v-if="comparison" class="card space-y-3" aria-label="BYMA and NYSE">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="font-semibold">
        {{ comparison.byma_symbol }} on BYMA and {{ comparison.us_symbol }} in the US
        <span class="text-sm font-normal text-slate-500">
          <template v-if="comparison.ratio">
            &middot; {{ comparison.ratio }} CEDEARs per share
          </template>
          <template v-else>
            &middot; no ratio yet:
            <RouterLink to="/cedears" class="text-indigo-600 hover:underline">set it</RouterLink>
          </template>
        </span>
      </h3>
      <div class="flex gap-1" role="group" aria-label="Source">
        <button
          v-for="(meta, key) in COMPARE_MODES"
          :key="key"
          :class="['btn', mode === key ? 'btn-primary' : '']"
          :aria-pressed="mode === key"
          @click="mode = key"
        >
          {{ meta.label }}
        </button>
      </div>
    </div>
    <p class="text-xs text-slate-500">
      <template v-if="mode === 'both'">
        The CEDEAR's dollar line (D) times the ratio is the price of one US share bought through
        BYMA.
      </template>
      <template v-else-if="mode === 'ccl'">
        <HelpTip
          label="Implied CCL"
          definition="Pesos price of the CEDEAR times the ratio, divided by the US price: the dollar rate this CEDEAR's price implies."
          interpretation="Above the other CEDEARs' rate, the CEDEAR is expensive in pesos; below it, cheap. Compare it on the Spreads page."
        />
        per day where both markets traded.
      </template>
    </p>
    <p v-if="missing" class="text-sm text-slate-500">
      No data for this view yet. Load the {{ mode === "nyse" ? "Yahoo" : "BYMA" }} pipeline, and set
      the ratio for the dollar and CCL views.
    </p>
    <CompareChart v-else :series="shown" />
  </section>
</template>
