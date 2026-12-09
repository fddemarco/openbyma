<script setup lang="ts">
import BrandMark from "@/components/BrandMark.vue";

/** The mark plus the name, set as one word in a single weight. */
withDefaults(defineProps<{ size?: number }>(), { size: 18 });
</script>

<template>
  <span class="inline-flex items-center gap-2 text-ink" :style="{ fontSize: `${size}px` }">
    <BrandMark :size="Math.round(size * 1.2)" />
    <span class="leading-none font-semibold tracking-tight">OpenBYMA</span>
  </span>
</template>
