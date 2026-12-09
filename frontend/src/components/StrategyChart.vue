<script setup lang="ts">
import { LineSeries, LineStyle, createChart, type IChartApi } from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { StrategyBacktest } from "@/lib/api/client";
import { strategyColor } from "@/lib/strategies";

/** Growth of 1 dollar for each strategy that has a result, plus the benchmark (dotted). */
const props = defineProps<{
  results: StrategyBacktest[];
  keys: string[];
  benchmark?: StrategyBacktest | null;
}>();

const BENCHMARK_COLOR = "#64748b";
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
    layout: { background: { color: "#ffffff" }, textColor: "#475569", fontSize: 11 },
    grid: { vertLines: { color: "#f1f5f9" }, horzLines: { color: "#f1f5f9" } },
  });
  chart = api;
  const shown = props.results.filter((result) => result.status === "ok");
  for (const result of shown) {
    const { color, dashed } = strategyColor(result.key, props.keys);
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
      color: BENCHMARK_COLOR,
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
      color: BENCHMARK_COLOR,
      dashed: true,
    });
  }
  api.timeScale().fitContent();
}

onMounted(build);
watch(() => [props.results, props.benchmark], build);
onBeforeUnmount(() => chart?.remove());
</script>

<template>
  <div>
    <ul class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600" aria-label="Legend">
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
