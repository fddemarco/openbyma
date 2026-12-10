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
import type { ResultPoint } from "@/user/api/client";
import { SERIES_COLORS } from "@/user/lib/indicators";
import { resultSeries } from "@/user/lib/instruments";
import { activeTheme, chartChrome, chartPalette, themedColor } from "@/lib/theme";

/** An instrument's result over time: realized + unrealized, and the realized part alone. */
const props = defineProps<{ points: ResultPoint[]; currency: string }>();

interface LegendEntry {
  key: "result" | "realized";
  label: string;
  color: string;
  dashed: boolean;
  series: ISeriesApi<SeriesType>;
}

const container = ref<HTMLDivElement | null>(null);
const legend = ref<LegendEntry[]>([]);
const hovered = ref<Record<string, number>>({});
let chart: IChartApi | null = null;

function onCrosshairMove(param: MouseEventParams<Time>) {
  const values: Record<string, number> = {};
  for (const entry of legend.value) {
    const point = param.seriesData.get(entry.series);
    if (point && "value" in point && typeof point.value === "number")
      values[entry.key] = point.value;
  }
  hovered.value = values;
}

function build() {
  chart?.remove();
  chart = null;
  legend.value = [];
  if (!container.value || !props.points.length) return;
  const api = createChart(container.value, {
    autoSize: true,
    ...chartChrome(),
    crosshair: { mode: CrosshairMode.Normal },
  });
  chart = api;
  const entries: LegendEntry[] = [];
  const lines: [LegendEntry["key"], string, string, boolean][] = [
    ["result", "Result (realized + unrealized)", themedColor(SERIES_COLORS[0] ?? ""), false],
    ["realized", "Realized", chartPalette().muted, true],
  ];
  for (const [key, label, color, dashed] of lines) {
    const series = api.addSeries(LineSeries, {
      color,
      lineWidth: dashed ? 1 : 2,
      lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: key === "result",
      priceFormat: { type: "price", precision: 0, minMove: 1 },
    });
    series.setData(resultSeries(props.points, key));
    if (key === "result")
      series.createPriceLine({
        price: 0,
        color: chartPalette().reference,
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "",
      });
    entries.push({ key, label, color, dashed, series });
  }
  legend.value = entries;
  api.timeScale().fitContent();
  api.subscribeCrosshairMove(onCrosshairMove);
}

onMounted(build);
watch(() => [props.points, activeTheme.value], build);
onBeforeUnmount(() => {
  chart?.remove();
  chart = null;
});
</script>

<template>
  <div>
    <ul class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink" aria-label="Legend">
      <li v-for="entry in legend" :key="entry.key" class="flex items-center gap-1">
        <span
          class="inline-block w-4 border-t-2"
          :class="entry.dashed ? 'border-dashed' : ''"
          :style="{ borderColor: entry.color }"
          aria-hidden="true"
        />
        {{ entry.label }}
        <span v-if="hovered[entry.key] !== undefined" class="num">{{
          Math.round(hovered[entry.key] ?? 0).toLocaleString("en-US")
        }}</span>
      </li>
    </ul>
    <div
      ref="container"
      class="h-64 w-full"
      role="img"
      :aria-label="`Result over time in ${currency}, ${points.length} days`"
    />
  </div>
</template>
