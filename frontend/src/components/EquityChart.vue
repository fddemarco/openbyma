<script setup lang="ts">
import {
  AreaSeries,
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
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { EquityPoint, StrategyResult } from "@/lib/api/client";
import { partialWindow, strategyStyle } from "@/lib/portfolio";

const props = defineProps<{ strategies: StrategyResult[]; benchmark: EquityPoint[] }>();

interface LegendEntry {
  key: string;
  label: string;
  color: string;
  dashed: boolean;
  series: ISeriesApi<SeriesType>;
  partial?: ISeriesApi<SeriesType>;
}

const BENCHMARK_COLOR = "#64748b";
const PARTIAL_SHADE = "rgba(148, 163, 184, 0.22)";
const container = ref<HTMLDivElement | null>(null);
const legend = ref<LegendEntry[]>([]);
const hovered = ref<Record<string, number>>({});
const partial = computed(() => partialWindow(props.strategies));
let chart: IChartApi | null = null;

function points(equity: EquityPoint[]) {
  return equity.map((point) => ({ time: point.trade_date, value: point.value }));
}

function onCrosshairMove(param: MouseEventParams<Time>) {
  const values: Record<string, number> = {};
  for (const entry of legend.value) {
    const point =
      param.seriesData.get(entry.series) ??
      (entry.partial ? param.seriesData.get(entry.partial) : undefined);
    if (point && "value" in point && typeof point.value === "number")
      values[entry.key] = point.value;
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
  if (partial.value) addPartialShade(api, partial.value.start, partial.value.end);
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
    const partialSeries = result.partial_equity.length
      ? addPartialLine(api, color, [...result.equity.slice(-1), ...result.partial_equity])
      : undefined;
    entries.push({
      key: result.strategy,
      label: result.label,
      color,
      dashed,
      series,
      partial: partialSeries,
    });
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

function addPartialShade(api: IChartApi, start: string, end: string) {
  const shade = api.addSeries(AreaSeries, {
    priceScaleId: "partial",
    lineVisible: false,
    topColor: PARTIAL_SHADE,
    bottomColor: PARTIAL_SHADE,
    crosshairMarkerVisible: false,
    priceLineVisible: false,
    lastValueVisible: false,
    autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 1 } }),
  });
  api.priceScale("partial").applyOptions({ visible: false, scaleMargins: { top: 0, bottom: 0 } });
  const days = props.benchmark
    .map((point) => point.trade_date)
    .filter((day) => day >= start && day <= end);
  shade.setData((days.length ? days : [start, end]).map((time) => ({ time, value: 1 })));
}

function addPartialLine(api: IChartApi, color: string, equity: EquityPoint[]) {
  const series = api.addSeries(LineSeries, {
    color,
    lineWidth: 1,
    lineStyle: LineStyle.Dotted,
    priceLineVisible: false,
    lastValueVisible: false,
  });
  series.setData(points(equity));
  return series;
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
      <li v-if="partial" class="flex items-center gap-1">
        <span
          class="inline-block h-3 w-4 rounded-sm"
          :style="{ backgroundColor: PARTIAL_SHADE }"
          aria-hidden="true"
        />
        Partial window
      </li>
    </ul>
    <div
      ref="container"
      class="h-80 w-full"
      role="img"
      :aria-label="`Growth of 1 for ${legend.length} portfolios, out of sample`"
    />
    <p v-if="partial" class="mt-2 text-xs text-slate-500">
      Gray area: the last {{ partial.days }} trading days ({{ partial.start }} &rarr;
      {{ partial.end }}) are not enough data for a whole rebalance window. There the dotted curves
      hold the weights the next refit would choose. These days are left out of the metrics.
    </p>
  </div>
</template>
