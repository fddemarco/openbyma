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
import type { PairAnalysis, PairPoint } from "@/user/api/client";
import { chartPoints } from "@/user/lib/compare";
import { SERIES_COLORS, formatValue } from "@/user/lib/indicators";
import { activeTheme, chartChrome, chartPalette, themedColor } from "@/lib/theme";

const props = defineProps<{ analysis: PairAnalysis; firstSlot: number; secondSlot: number }>();

const PANES = [
  { title: "Prices, rebased to 100", height: 220 },
  { title: "Ratio first / second, average and band", height: 150 },
  { title: "Z-score of the ratio", height: 110 },
  { title: "Rolling correlation of daily returns", height: 100 },
  { title: "Rolling beta of the first on the second", height: 100 },
];

interface LegendEntry {
  key: string;
  label: string;
  color: string;
  dashed: boolean;
  pane: number;
  series: ISeriesApi<SeriesType>;
}

const container = ref<HTMLDivElement | null>(null);
const legend = ref<LegendEntry[]>([]);
const hovered = ref<Record<string, number>>({});
const hoveredDay = ref<string | null>(null);
let chart: IChartApi | null = null;

function seriesColor(slot: number): string {
  return themedColor(SERIES_COLORS[slot % SERIES_COLORS.length] ?? SERIES_COLORS[0]!);
}

function points(key: keyof PairPoint) {
  return chartPoints(
    props.analysis.points.map((point) => ({
      trade_date: point.trade_date,
      value: point[key] as number | null,
    })),
  );
}

function onCrosshairMove(param: MouseEventParams<Time>) {
  const values: Record<string, number> = {};
  for (const entry of legend.value) {
    const point = param.seriesData.get(entry.series);
    if (point && "value" in point && typeof point.value === "number")
      values[entry.key] = point.value;
  }
  hovered.value = values;
  hoveredDay.value = typeof param.time === "string" ? param.time : null;
}

function build() {
  chart?.remove();
  chart = null;
  legend.value = [];
  if (!container.value || !props.analysis.points.length) return;
  const api = createChart(container.value, {
    autoSize: true,
    ...chartChrome(),
    crosshair: { mode: CrosshairMode.Normal },
  });
  chart = api;
  const palette = chartPalette();
  const firstColor = seriesColor(props.firstSlot);
  const secondColor = seriesColor(props.secondSlot);
  const entries: LegendEntry[] = [];

  function add(
    key: keyof PairPoint,
    label: string,
    color: string,
    pane: number,
    dashed = false,
    width: 1 | 2 = 2,
  ) {
    const series = api.addSeries(
      LineSeries,
      {
        color,
        lineWidth: width,
        lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
      },
      pane,
    );
    series.setData(points(key));
    entries.push({ key, label, color, dashed, pane, series });
    return series;
  }

  function reference(series: ISeriesApi<SeriesType>, levels: number[]) {
    for (const price of levels) {
      series.createPriceLine({
        price,
        color: palette.reference,
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "",
      });
    }
  }

  add("first", props.analysis.first, firstColor, 0);
  add("second", props.analysis.second, secondColor, 0);
  add("ratio", "Ratio", firstColor, 1);
  add("ratio_mean", `Average (${props.analysis.window} days)`, palette.muted, 1, false, 1);
  add("ratio_upper", "Upper band", palette.muted, 1, true, 1);
  add("ratio_lower", "Lower band", palette.muted, 1, true, 1);
  reference(add("zscore", "Z-score", firstColor, 2), [-2, 0, 2]);
  reference(add("correlation", "Correlation", firstColor, 3), [0]);
  reference(add("beta", "Beta", firstColor, 4), [0, 1]);
  legend.value = entries;
  // Stretch factors share the height in proportion, whatever size the container ends up.
  api.panes().forEach((pane, index) => pane.setStretchFactor(PANES[index]?.height ?? 100));
  api.timeScale().fitContent();
  api.subscribeCrosshairMove(onCrosshairMove);
}

function shown(entry: LegendEntry): string {
  const value = hovered.value[entry.key];
  if (value !== undefined) return formatValue(value);
  const last = points(entry.key as keyof PairPoint).at(-1);
  return last ? formatValue(last.value) : "\u2014";
}

onMounted(build);
watch(() => [props.analysis, props.firstSlot, props.secondSlot, activeTheme.value], build);
onBeforeUnmount(() => {
  chart?.remove();
  chart = null;
});
</script>

<template>
  <div>
    <div class="mb-2 space-y-1 text-xs text-ink" aria-label="Legend">
      <p class="num text-ink-2">{{ hoveredDay ?? "Latest" }}</p>
      <ul
        v-for="(pane, index) in PANES"
        :key="pane.title"
        class="flex flex-wrap items-center gap-x-4 gap-y-1"
      >
        <li class="w-72 text-ink-2">{{ pane.title }}</li>
        <li
          v-for="entry in legend.filter((item) => item.pane === index)"
          :key="entry.key"
          class="flex items-center gap-1"
        >
          <span
            class="inline-block w-4 border-t-2"
            :class="entry.dashed ? 'border-dashed' : ''"
            :style="{ borderColor: entry.color }"
            aria-hidden="true"
          />
          {{ entry.label }}
          <span class="num text-ink-2">{{ shown(entry) }}</span>
        </li>
      </ul>
    </div>
    <div
      ref="container"
      class="h-[720px] w-full"
      role="img"
      :aria-label="`${analysis.first} against ${analysis.second}: prices, ratio, z-score, correlation and beta`"
    />
  </div>
</template>
