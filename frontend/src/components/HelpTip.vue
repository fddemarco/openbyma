<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";

defineProps<{
  label: string;
  meta?: string; // classification line under the title
  params?: string;
  definition: string;
  interpretation?: string;
}>();

// The term itself is the trigger. Hover only hints; a click opens the explanation over the
// whole page, which also works on touch screens and inside scrolling tables.
const open = ref(false);
const trigger = ref<HTMLButtonElement | null>(null);
const closeButton = ref<HTMLButtonElement | null>(null);
const titleId = useId();

function onKeydown(event: KeyboardEvent) {
  if (event.key === "Escape") open.value = false;
}

watch(open, async (isOpen) => {
  if (isOpen) {
    document.addEventListener("keydown", onKeydown);
    await nextTick();
    closeButton.value?.focus();
  } else {
    document.removeEventListener("keydown", onKeydown);
    trigger.value?.focus();
  }
});

onBeforeUnmount(() => document.removeEventListener("keydown", onKeydown));
</script>

<template>
  <span class="group relative inline-flex">
    <button
      ref="trigger"
      type="button"
      class="cursor-pointer text-left font-semibold text-indigo-700 underline decoration-dotted underline-offset-2 hover:decoration-solid focus-visible:outline-2 focus-visible:outline-indigo-500"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click.stop.prevent="open = true"
    >
      <slot>{{ label }}</slot>
    </button>
    <span
      aria-hidden="true"
      class="pointer-events-none absolute top-full left-1/2 z-20 mt-1 hidden -translate-x-1/2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-normal tracking-normal whitespace-nowrap text-white normal-case group-hover:block"
    >
      Click for details
    </span>
    <Teleport to="body">
      <div
        v-if="open"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
        @click.self="open = false"
      >
        <div
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          class="max-h-full w-full max-w-lg overflow-y-auto rounded-lg bg-white p-6 text-left text-sm whitespace-normal text-slate-700 shadow-xl"
        >
          <div class="flex items-start justify-between gap-4">
            <h3 :id="titleId" class="text-base font-semibold text-slate-900">
              {{ label }}
              <span v-if="params" class="font-normal text-slate-500">({{ params }})</span>
            </h3>
            <button
              ref="closeButton"
              type="button"
              class="rounded px-1 text-lg leading-none text-slate-400 hover:text-slate-700"
              aria-label="Close"
              @click="open = false"
            >
              &times;
            </button>
          </div>
          <p v-if="meta" class="mt-0.5 text-xs tracking-wide text-slate-500 uppercase">
            {{ meta }}
          </p>
          <p class="mt-3">{{ definition }}</p>
          <p v-if="interpretation" class="mt-3">
            <span class="font-semibold">How to read it:</span> {{ interpretation }}
          </p>
        </div>
      </div>
    </Teleport>
  </span>
</template>
