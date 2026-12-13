<script setup lang="ts">
import { computed } from "vue";
import type { InstrumentLine } from "@/user/api/client";
import { signalSplit } from "@/user/lib/instruments";

/** Positive / neutral / negative indicator counts: arrows and numbers, plus a thin bar. */
const props = defineProps<{
  line: Pick<InstrumentLine, "signals_positive" | "signals_neutral" | "signals_negative">;
  bar?: boolean;
}>();

const split = computed(() => signalSplit(props.line));
const label = computed(() =>
  split.value
    ? `${split.value.positive} positive, ${split.value.neutral} neutral, ${split.value.negative} negative indicators`
    : "No indicator signals",
);
</script>

<template>
  <span v-if="split" class="inline-flex flex-col gap-0.5" :aria-label="label" :title="label">
    <span class="num inline-flex gap-2 whitespace-nowrap text-xs">
      <span class="text-gain">&#x25B2;{{ split.positive }}</span>
      <span class="text-ink-2">&#x25C6;{{ split.neutral }}</span>
      <span class="text-loss">&#x25BC;{{ split.negative }}</span>
    </span>
    <span
      v-if="bar && split.total"
      class="flex h-1 w-20 overflow-hidden rounded bg-sunken"
      aria-hidden="true"
    >
      <span class="bg-gain-mark" :style="{ width: `${(100 * split.positive) / split.total}%` }" />
      <span class="bg-line-strong" :style="{ width: `${(100 * split.neutral) / split.total}%` }" />
      <span class="bg-loss-mark" :style="{ width: `${(100 * split.negative) / split.total}%` }" />
    </span>
  </span>
  <span v-else class="text-ink-3">-</span>
</template>
