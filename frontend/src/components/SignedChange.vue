<script setup lang="ts">
import { computed } from "vue";
import { DIRECTION_STYLES, changeDirection } from "@/lib/format";

/** A signed return or change: gain/loss color plus an arrow, so it reads without color too. */
const props = defineProps<{ value: number | null | undefined; text: string }>();

const style = computed(() => DIRECTION_STYLES[changeDirection(props.value)]);
</script>

<template>
  <span class="num whitespace-nowrap" :class="style.tone"
    ><span v-if="style.arrow" class="mr-0.5 text-[0.8em]" aria-hidden="true">{{ style.arrow }}</span
    >{{ text }}</span
  >
</template>
