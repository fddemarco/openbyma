<script setup lang="ts">
import { computed } from "vue";
import { nextPreference, setThemePreference, themePreference } from "@/lib/theme";

const LABELS = { system: "System", light: "Light", dark: "Dark" } as const;

const label = computed(() => LABELS[themePreference.value]);
const next = computed(() => LABELS[nextPreference(themePreference.value)]);

function cycle() {
  setThemePreference(nextPreference(themePreference.value));
}
</script>

<template>
  <button
    type="button"
    class="btn gap-1.5 px-2.5"
    :aria-label="`Theme: ${label}. Switch to ${next}`"
    :title="`Switch to ${next}`"
    @click="cycle"
  >
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <circle cx="8" cy="8" r="6" stroke="currentColor" stroke-width="1.5" />
      <path v-if="themePreference === 'system'" d="M8 2a6 6 0 0 1 0 12Z" fill="currentColor" />
      <path
        v-else-if="themePreference === 'dark'"
        d="M10.5 3.2A5 5 0 1 0 12.8 9.6 4 4 0 0 1 10.5 3.2Z"
        fill="currentColor"
      />
      <circle v-else cx="8" cy="8" r="2.5" fill="currentColor" />
    </svg>
    {{ label }}
  </button>
</template>
