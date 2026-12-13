<script setup lang="ts">
import { LineSeries, LineStyle, createChart, type IChartApi } from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { StrategyBacktest } from "@/user/api/client";
import { strategyColor } from "@/user/lib/strategies";
import { activeTheme, chartChrome, chartPalette, themedColor } from "@/lib/theme";

/** Growth of 1 dollar for each strategy that has a result, plus the benchmark (dotted). */
const props = defineProps<{
  results: StrategyBacktest[];
  keys: string[];
  benchmark?: StrategyBacktest | null;
}>();

const container = ref<HTMLDivElement | null>(null);
const legend = ref<{ key: string; name: string; color: string; dashed: boolean }[]>([]);
let chart: IChartApi | null = null;

function build() {
  chart?.remove();
  chart = null;
  legend.value = [];
  if (!container.value) return;
  const api = createChart(container.value, {
    autoSize: true,
    ...chartChrome(),
  });
  chart = api;
  const shown = props.results.filter((result) => result.status === "ok");
  for (const result of shown) {
    const style = strategyColor(result.key, props.keys);
    const color = themedColor(style.color);
    const dashed = style.dashed;
    const series = api.addSeries(LineSeries, {
      color,
      lineWidth: 2,
      lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    series.setData(result.equity.map((point) => ({ time: point.trade_date, value: point.value })));
    legend.value.push({ key: result.key, name: result.name, color, dashed });
  }
  const benchmark = props.benchmark;
  if (benchmark?.status === "ok") {
    const series = api.addSeries(LineSeries, {
      color: chartPalette().muted,
      lineWidth: 1,
      lineStyle: LineStyle.Dotted,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    series.setData(
      benchmark.equity.map((point) => ({ time: point.trade_date, value: point.value })),
    );
    legend.value.push({
      key: "benchmark",
      name: benchmark.name,
      color: chartPalette().muted,
      dashed: true,
    });
  }
  api.timeScale().fitContent();
}

onMounted(build);
watch(() => [props.results, props.benchmark, activeTheme.value], build);
onBeforeUnmount(() => chart?.remove());
</script>

<template>
  <div>
    <ul class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2" aria-label="Legend">
      <li v-for="entry in legend" :key="entry.key" class="flex items-center gap-1">
        <span
          class="inline-block w-4 border-t-2"
          :style="{ borderColor: entry.color, borderStyle: entry.dashed ? 'dashed' : 'solid' }"
        />
        {{ entry.name }}
      </li>
    </ul>
    <div
      ref="container"
      class="h-72 w-full"
      role="img"
      :aria-label="`Growth of 1 dollar: ${legend.map((entry) => entry.name).join(', ')}`"
    />
  </div>
</template>
