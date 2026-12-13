<script setup lang="ts">
import { computed } from "vue";
import HelpTip from "@/components/HelpTip.vue";
import type { RiskMeasure, RiskMeasureInfo, StrategyInfo } from "@/user/api/client";
import { RISK_BAND_CLASSES, riskPosition, riskProfileOf } from "@/user/lib/portfolio";

const props = defineProps<{
  measures: RiskMeasureInfo[];
  strategies: StrategyInfo[];
  measure: RiskMeasure;
  limit: number | null;
}>();

const emit = defineEmits<{
  change: [value: { riskMeasure: RiskMeasure; riskLimit: number | null }];
}>();

const info = computed(() => props.measures.find((item) => item.measure === props.measure));
const profile = computed(() => riskProfileOf(props.limit, info.value));
const enforcing = computed(() =>
  props.strategies.filter((strategy) => strategy.enforces_cap).map((strategy) => strategy.label),
);
const GRADIENT =
  "linear-gradient(to right, var(--color-ok) 0%, var(--color-ok) 25%, var(--color-warn) 50%, " +
  "var(--color-danger) 75%, var(--color-danger) 100%)";

function percent(value: number): string {
  return `${Number((value * 100).toFixed(1))}%`;
}

/** Switching measure keeps the profile: Moderate volatility becomes Moderate CVaR. */
function chooseMeasure(next: RiskMeasure) {
  const nextInfo = props.measures.find((item) => item.measure === next);
  const current = profile.value;
  let limit = props.limit;
  if (current === "custom") limit = null;
  else if (current !== "none")
    limit = nextInfo?.presets.find((preset) => preset.profile === current)?.limit ?? null;
  emit("change", { riskMeasure: next, riskLimit: limit });
}

function chooseLimit(limit: number | null) {
  emit("change", { riskMeasure: props.measure, riskLimit: limit });
}

function customLimit(event: Event) {
  const value = Number((event.target as HTMLInputElement).value);
  chooseLimit(Number.isFinite(value) && value > 0 ? value / 100 : null);
}
</script>

<template>
  <fieldset class="space-y-2">
    <legend class="flex items-center gap-1 text-xs font-semibold text-ink-2 uppercase">
      <HelpTip
        label="Risk cap"
        meta="Portfolio constraint"
        definition="A ceiling on the portfolio's risk, enforced as a hard constraint every time a strategy is refit on its training window."
        interpretation="Pick how much risk you can live with. If no mix of the tickers gets under the cap on a window, the strategy holds the least risky mix instead and the results say how often that happened."
      />
    </legend>
    <div class="flex flex-wrap gap-x-4 gap-y-1" role="radiogroup" aria-label="Risk measure">
      <label v-for="item in measures" :key="item.measure" class="inline-flex items-center gap-1">
        <input
          type="radio"
          name="risk-measure"
          :value="item.measure"
          :checked="item.measure === measure"
          @change="chooseMeasure(item.measure)"
        />
        <HelpTip
          :label="item.label"
          :meta="item.method"
          :definition="item.definition"
          :interpretation="item.interpretation"
        />
      </label>
    </div>
    <div class="grid grid-cols-4 gap-1" role="radiogroup" aria-label="Risk profile">
      <button
        type="button"
        role="radio"
        :aria-checked="profile === 'none'"
        class="rounded border px-2 py-1 text-left transition-colors"
        :class="[
          RISK_BAND_CLASSES.none,
          profile === 'none' ? 'ring-2 ring-accent' : 'opacity-80 hover:opacity-100',
        ]"
        @click="chooseLimit(null)"
      >
        <span class="block font-semibold">None</span>
        <span class="block text-xs">no cap</span>
      </button>
      <button
        v-for="preset in info?.presets ?? []"
        :key="preset.profile"
        type="button"
        role="radio"
        :aria-checked="profile === preset.profile"
        class="rounded border px-2 py-1 text-left transition-colors"
        :class="[
          RISK_BAND_CLASSES[preset.profile],
          profile === preset.profile ? 'ring-2 ring-accent' : 'opacity-80 hover:opacity-100',
        ]"
        @click="chooseLimit(preset.limit)"
      >
        <span class="block font-semibold">{{ preset.label }}</span>
        <span class="block text-xs num">&le; {{ percent(preset.limit) }}</span>
      </button>
    </div>
    <div v-if="info" class="relative pt-1 pb-4" aria-hidden="true">
      <div
        class="h-2 rounded-full"
        :class="limit === null ? 'opacity-30' : ''"
        :style="{ background: GRADIENT }"
      />
      <span
        v-for="preset in info.presets"
        :key="preset.profile"
        class="absolute top-0 h-4 border-l border-ink-3"
        :style="{ left: `${riskPosition(preset.limit, info) * 100}%` }"
      />
      <span
        v-if="limit !== null"
        data-testid="risk-marker"
        class="absolute top-0 size-4 -translate-x-1/2 rounded-full border-2 border-surface bg-ink shadow"
        :style="{ left: `${riskPosition(limit, info) * 100}%` }"
      />
      <span class="absolute bottom-0 left-0 text-xs text-ink-3">calmer</span>
      <span class="absolute right-0 bottom-0 text-xs text-ink-3">riskier</span>
    </div>
    <label class="flex items-center gap-2" for="risk-limit">
      <span class="text-xs text-ink-2">
        {{ profile === "custom" ? "Custom limit" : "Limit" }} ({{ info?.label ?? "" }}, %)
      </span>
      <input
        id="risk-limit"
        class="input w-24"
        type="number"
        min="0.1"
        max="500"
        step="0.5"
        placeholder="none"
        :value="limit === null ? '' : Number((limit * 100).toFixed(2))"
        @change="customLimit"
      />
    </label>
    <details v-if="info" class="text-xs text-ink-2">
      <summary class="cursor-pointer text-ink">How the cap works and references</summary>
      <p class="mt-1">{{ info.method }}</p>
      <p class="mt-1">
        Enforced by {{ enforcing.join(", ") }}. The other strategies size by rules of thumb, so they
        are not capped; the results flag them when they run above the limit.
      </p>
      <p class="mt-1">
        Presets come from two years of daily peso returns of 20 leading-panel stocks: Conservative
        sits just above what the least risky mix reaches, Moderate near equal weight, Aggressive
        near a single stock. Dollar or CEDEAR universes run calmer.
      </p>
      <ul class="mt-1 list-disc pl-4">
        <li v-for="reference in info.references" :key="reference.url">
          <a
            :href="reference.url"
            target="_blank"
            rel="noopener"
            class="text-accent hover:underline"
            >{{ reference.title }}</a
          >
        </li>
      </ul>
    </details>
  </fieldset>
</template>
