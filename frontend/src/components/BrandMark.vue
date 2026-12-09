<script setup lang="ts">
/**
 * The OpenBYMA mark: two daily candles on a tile, the second closing higher in the accent.
 * Below 20 px the wicks are dropped so the bodies stay crisp. Colors follow the active mode.
 */
withDefaults(defineProps<{ size?: number }>(), { size: 20 });
</script>

<template>
  <svg :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true" class="shrink-0">
    <rect width="32" height="32" rx="7" fill="var(--color-ink)" />
    <template v-if="size >= 20">
      <line
        x1="11"
        y1="9"
        x2="11"
        y2="24"
        stroke="var(--color-surface)"
        stroke-width="1.6"
        stroke-linecap="round"
      />
      <line
        x1="21"
        y1="5.5"
        x2="21"
        y2="22"
        stroke="var(--color-mark-up)"
        stroke-width="1.6"
        stroke-linecap="round"
      />
    </template>
    <rect x="8" y="12" width="6" height="9" rx="1" fill="var(--color-surface)" />
    <rect x="18" y="7.5" width="6" height="12" rx="1" fill="var(--color-mark-up)" />
  </svg>
</template>
