<script setup lang="ts">
import type { Result } from "vega-embed";
import type { TopLevelSpec } from "vega-lite";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { themed } from "@/lib/vega";
import { activeTheme } from "@/lib/theme";

const props = withDefaults(
  defineProps<{
    spec: TopLevelSpec;
    // Describes the chart for screen readers; pair it with a table view of the data.
    label: string;
    height?: number;
  }>(),
  { height: 240 },
);

const container = ref<HTMLDivElement | null>(null);
const error = ref<string | null>(null);
let view: Result | null = null;

async function render() {
  view?.finalize();
  view = null;
  if (!container.value) return;
  try {
    // SVG keeps marks in the DOM: crisp, inspectable and testable in jsdom.
    // Props are reactive proxies, which vega-embed cannot structuredClone; specs are plain JSON.
    const spec = JSON.parse(JSON.stringify(themed(props.spec, props.height)));
    // Loaded on first use: Vega is large, and only some pages chart with it.
    const { default: embed } = await import("vega-embed");
    view = await embed(container.value, spec, {
      renderer: "svg",
      actions: false,
      tooltip: true,
    });
    error.value = null;
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : String(failure);
  }
}

onMounted(render);
watch(() => [props.spec, props.height, activeTheme.value], render);
onBeforeUnmount(() => view?.finalize());
</script>

<template>
  <!-- vega-embed rewrites the container's attributes, so the label sits on the wrapper. -->
  <figure :aria-label="label">
    <div ref="container" class="w-full" />
    <p v-if="error" class="text-sm text-danger">Chart failed: {{ error }}</p>
  </figure>
</template>
