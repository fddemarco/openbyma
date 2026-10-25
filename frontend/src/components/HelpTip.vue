<script setup lang="ts">
import { computed, ref, useId } from "vue";

defineProps<{
  label: string;
  meta?: string; // classification line under the title
  params?: string;
  definition: string;
  interpretation?: string;
}>();

// Opens on hover and keyboard focus; a click pins it open (touch screens have no hover).
const hovered = ref(false);
const pinned = ref(false);
const open = computed(() => hovered.value || pinned.value);
const tooltipId = useId();

function close() {
  hovered.value = false;
  pinned.value = false;
}
</script>

<template>
  <span
    class="relative inline-flex align-middle"
    @mouseenter="hovered = true"
    @mouseleave="hovered = false"
  >
    <button
      type="button"
      class="inline-flex h-4 w-4 items-center justify-center rounded-full text-[11px] leading-none text-slate-400 hover:text-indigo-600 focus:text-indigo-600 focus:outline-none"
      :aria-label="`About ${label}`"
      :aria-describedby="open ? tooltipId : undefined"
      :aria-expanded="open"
      @click.stop.prevent="pinned = !pinned"
      @focus="hovered = true"
      @blur="close"
      @keydown.escape="close"
    >
      ⓘ
    </button>
    <span
      v-if="open"
      :id="tooltipId"
      role="tooltip"
      class="absolute top-5 left-1/2 z-20 w-72 max-w-[80vw] -translate-x-1/2 rounded-md border border-slate-200 bg-white p-3 text-left text-xs font-normal whitespace-normal text-slate-700 normal-case shadow-lg"
    >
      <span class="block font-semibold text-slate-900">
        {{ label }}
        <span v-if="params" class="font-normal text-slate-500">({{ params }})</span>
      </span>
      <span v-if="meta" class="mt-0.5 block text-[11px] tracking-wide text-slate-500 uppercase">{{
        meta
      }}</span>
      <span class="mt-2 block">{{ definition }}</span>
      <span v-if="interpretation" class="mt-2 block"
        ><span class="font-semibold">How to read it:</span> {{ interpretation }}</span
      >
    </span>
  </span>
</template>
