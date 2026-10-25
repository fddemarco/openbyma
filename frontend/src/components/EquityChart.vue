<script setup lang="ts">
import {
  CrosshairMode,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesType,
  type Time,
} from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { EquityPoint, StrategyResult } from "@/lib/api/client";
import { strategyStyle } from "@/lib/portfolio";

const props = defineProps<{ strategies: StrategyResult[]; benchmark: EquityPoint[] }>();

interface LegendEntry {
  key: string;
  label: string;
  color: string;
  dashed: boolean;
  series: ISeriesApi<SeriesType>;
}

const BENCHMARK_COLOR = "#64748b";
const container = ref<HTMLDivElement | null>(null);
const legend = ref<LegendEntry[]>([]);
const hovered = ref<Record<string, number>>({});
let chart: IChartApi | null = null;

function points(equity: EquityPoint[]) {
  return equity.map((point) => ({ time: point.trade_date, value: point.value }));
}

function onCrosshairMove(param: MouseEventParams<Time>) {
  const values: Record<string, number> = {};
  for (const entry of legend.value) {
    const point = param.seriesData.get(entry.series);
    if (point && "value" in point) values[entry.key] = point.value;
  }
  hovered.value = values;
}

function build() {
  chart?.remove();
  chart = null;
  legend.value = [];
  if (!container.value) return;
  const api = createChart(container.value, {
    autoSize: true,
    layout: { background: { color: "#ffffff" }, textColor: "#475569", fontSize: 11 },
    grid: { vertLines: { color: "#f1f5f9" }, horzLines: { color: "#f1f5f9" } },
    crosshair: { mode: CrosshairMode.Normal },
  });
  chart = api;
  const entries: LegendEntry[] = [];
  for (const result of props.strategies) {
    if (!result.equity.length) continue;
    const { color, dashed } = strategyStyle(result.strategy);
    const series = api.addSeries(LineSeries, {
      color,
      lineWidth: 2,
      lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    series.setData(points(result.equity));
    entries.push({ key: result.strategy, label: result.label, color, dashed, series });
  }
  if (props.benchmark.length) {
    const series = api.addSeries(LineSeries, {
      color: BENCHMARK_COLOR,
      lineWidth: 1,
      lineStyle: LineStyle.Dotted,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    series.setData(points(props.benchmark));
    entries.push({
      key: "benchmark",
      label: "S&P Merval",
      color: BENCHMARK_COLOR,
      dashed: true,
      series,
    });
  }
  legend.value = entries;
  api.timeScale().fitContent();
  api.subscribeCrosshairMove(onCrosshairMove);
}

onMounted(build);
watch(() => [props.strategies, props.benchmark], build);
onBeforeUnmount(() => {
  chart?.remove();
  chart = null;
});
</script>

<template>
  <div>
    <ul class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-700" aria-label="Legend">
      <li v-for="entry in legend" :key="entry.key" class="flex items-center gap-1">
        <span
          class="inline-block w-4 border-t-2"
          :class="entry.dashed ? 'border-dashed' : ''"
          :style="{ borderColor: entry.color }"
          aria-hidden="true"
        />
        {{ entry.label }}
        <span v-if="hovered[entry.key] !== undefined" class="font-mono">{{
          hovered[entry.key]?.toFixed(3)
        }}</span>
      </li>
    </ul>
    <div
      ref="container"
      class="h-80 w-full"
      role="img"
      :aria-label="`Growth of 1 for ${legend.length} portfolios, out of sample`"
    />
  </div>
</template>
