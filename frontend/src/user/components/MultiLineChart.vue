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
import { chartPoints, formatIndicator, type ChartPoint } from "@/user/lib/compare";
import { SERIES_COLORS } from "@/user/lib/indicators";
import { activeTheme, chartChrome, chartPalette, themedColor } from "@/lib/theme";

/** One ticker's line; `slot` picks its color, fixed per ticker across the page's charts. */
export interface ChartLine {
  key: string;
  label: string;
  slot: number;
  points: { trade_date: string; value: number | null | undefined }[];
}

const props = withDefaults(
  defineProps<{
    lines: ChartLine[];
    label: string;
    referenceLines?: number[];
    percent?: boolean;
    height?: string;
  }>(),
  { referenceLines: () => [], percent: false, height: "h-80" },
);

interface LegendEntry {
  key: string;
  label: string;
  color: string;
  dashed: boolean;
  last: number | null;
  series: ISeriesApi<SeriesType>;
}

const container = ref<HTMLDivElement | null>(null);
const legend = ref<LegendEntry[]>([]);
const hovered = ref<Record<string, number>>({});
let chart: IChartApi | null = null;

function lineColor(slot: number): string {
  return themedColor(SERIES_COLORS[slot % SERIES_COLORS.length] ?? SERIES_COLORS[0]!);
}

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
  hovered.value = {};
  if (!container.value) return;
  const api = createChart(container.value, {
    autoSize: true,
    ...chartChrome(),
    crosshair: { mode: CrosshairMode.Normal },
    localization: { priceFormatter: (value: number) => formatIndicator(value, props.percent) },
  });
  chart = api;
  const entries: LegendEntry[] = [];
  for (const line of props.lines) {
    const data: ChartPoint[] = chartPoints(line.points);
    if (!data.length) continue;
    // Past the palette, the same hues come back dashed.
    const dashed = line.slot >= SERIES_COLORS.length;
    const color = lineColor(line.slot);
    const series = api.addSeries(LineSeries, {
      color,
      lineWidth: 2,
      lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: true,
      title: line.label,
    });
    series.setData(data);
    entries.push({
      key: line.key,
      label: line.label,
      color,
      dashed,
      last: data[data.length - 1]?.value ?? null,
      series,
    });
  }
  const first = entries[0];
  if (first) {
    for (const level of props.referenceLines) {
      first.series.createPriceLine({
        price: level,
        color: chartPalette().reference,
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "",
      });
    }
  }
  legend.value = entries;
  api.timeScale().fitContent();
  api.subscribeCrosshairMove(onCrosshairMove);
}

onMounted(build);
watch(() => [props.lines, props.referenceLines, props.percent, activeTheme.value], build);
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
        <span class="font-semibold">{{ entry.label }}</span>
        <span class="num text-ink-2">{{
          formatIndicator(hovered[entry.key] ?? entry.last ?? NaN, percent)
        }}</span>
      </li>
    </ul>
    <div ref="container" :class="[height, 'w-full']" role="img" :aria-label="label" />
  </div>
</template>
