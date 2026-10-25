<script setup lang="ts">
import {
  CandlestickSeries,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesType,
  type Time,
} from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import InfoTip from "@/components/InfoTip.vue";
import type { IndicatorBar, IndicatorInfo, TargetSet } from "@/lib/api/client";
import {
  DOWN_COLOR,
  SERIES_COLORS,
  UP_COLOR,
  formatValue,
  patternMarkers,
  seriesPoints,
  type Study,
} from "@/lib/indicators";
import { targetCone } from "@/lib/targets";

const props = defineProps<{
  bars: IndicatorBar[];
  overlays: Study[];
  panes: Study[];
  showPatterns: boolean;
  // Stable color slot per study id, so toggling one study never repaints the others.
  colorSlots: Record<string, number>;
  targets?: TargetSet | null;
}>();

interface LegendEntry {
  info: IndicatorInfo;
  color: string;
  pane: number;
  series: ISeriesApi<SeriesType>;
}

const container = ref<HTMLDivElement | null>(null);
const legend = ref<LegendEntry[]>([]);
const hovered = ref<Record<string, number>>({});
const hoveredBar = ref<IndicatorBar | null>(null);
let chart: IChartApi | null = null;

const PANE_HEIGHT = 120;

function colorFor(study: Study, member: number): string {
  const slot = props.colorSlots[study.id] ?? 0;
  return SERIES_COLORS[(slot + member) % SERIES_COLORS.length] ?? "#2a78d6";
}

function addStudy(api: IChartApi, study: Study, pane: number): LegendEntry[] {
  return study.columns.map((info, member) => {
    const color = colorFor(study, member);
    const points = seriesPoints(props.bars, info.column);
    const isHistogram = info.column === "macd_hist";
    const series: ISeriesApi<SeriesType> = isHistogram
      ? api.addSeries(HistogramSeries, { color, priceLineVisible: false }, pane)
      : api.addSeries(
          LineSeries,
          {
            color,
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: false,
            // Parabolic SAR is drawn as dots, as charting platforms show it.
            lineVisible: info.column !== "psar",
            pointMarkersVisible: info.column === "psar",
            pointMarkersRadius: 2,
            lineStyle: info.column.endsWith("_mid") ? LineStyle.Dashed : LineStyle.Solid,
          },
          pane,
        );
    series.setData(
      isHistogram
        ? points.map((point) => ({
            ...point,
            color: point.value >= 0 ? UP_COLOR : DOWN_COLOR,
          }))
        : points,
    );
    for (const price of info.reference_lines) {
      series.createPriceLine({
        price,
        color: "#94a3b8",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "",
      });
    }
    return { info, color, pane, series };
  });
}

function onCrosshairMove(param: MouseEventParams<Time>) {
  const values: Record<string, number> = {};
  for (const entry of legend.value) {
    const point = param.seriesData.get(entry.series);
    if (point && "value" in point) values[entry.info.column] = point.value;
  }
  hovered.value = values;
  const time = typeof param.time === "string" ? param.time : null;
  hoveredBar.value = props.bars.find((bar) => bar.trade_date === time) ?? null;
}

function build() {
  chart?.remove();
  chart = null;
  legend.value = [];
  if (!container.value || props.bars.length === 0) return;
  const api = createChart(container.value, {
    autoSize: true,
    layout: { background: { color: "#ffffff" }, textColor: "#475569", fontSize: 11 },
    grid: { vertLines: { color: "#f1f5f9" }, horzLines: { color: "#f1f5f9" } },
    crosshair: { mode: CrosshairMode.Normal },
    timeScale: { borderColor: "#e2e8f0" },
    rightPriceScale: { borderColor: "#e2e8f0" },
  });
  chart = api;

  const candles = api.addSeries(CandlestickSeries, {
    upColor: UP_COLOR,
    downColor: DOWN_COLOR,
    wickUpColor: UP_COLOR,
    wickDownColor: DOWN_COLOR,
    borderVisible: false,
  });
  candles.setData(
    props.bars.map((bar) => ({
      time: bar.trade_date,
      open: bar.open,
      high: bar.high,
      low: bar.low,
      close: bar.close,
    })),
  );
  const volume = api.addSeries(HistogramSeries, {
    priceScaleId: "volume",
    priceFormat: { type: "volume" },
    priceLineVisible: false,
    lastValueVisible: false,
  });
  volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
  volume.setData(
    props.bars.map((bar) => ({
      time: bar.trade_date,
      value: bar.volume,
      color: bar.close >= bar.open ? "#1baf7a55" : "#e3494855",
    })),
  );
  if (props.showPatterns) {
    createSeriesMarkers(
      candles,
      patternMarkers(props.bars).map((marker) => ({
        time: marker.time,
        position: marker.bullish ? "belowBar" : "aboveBar",
        shape: marker.bullish ? "arrowUp" : "arrowDown",
        color: marker.bullish ? UP_COLOR : DOWN_COLOR,
        text: marker.bullish ? "▲" : "▼",
        id: marker.text,
      })),
    );
  }

  const entries = props.overlays.flatMap((study) => addStudy(api, study, 0));
  props.panes.forEach((study, index) => entries.push(...addStudy(api, study, index + 1)));
  legend.value = entries;
  if (props.targets?.targets.length) addTargetCone(api, props.targets);
  api.panes().forEach((pane, index) => {
    if (index > 0) pane.setHeight(PANE_HEIGHT);
  });
  api.timeScale().fitContent();
  api.subscribeCrosshairMove(onCrosshairMove);
}

function addTargetCone(api: IChartApi, targets: TargetSet) {
  const cone = targetCone(targets);
  const lines: [keyof typeof cone, string, string][] = [
    ["sell", DOWN_COLOR, "Sell target"],
    ["expected", "#475569", "Expected"],
    ["buy", UP_COLOR, "Buy target"],
  ];
  for (const [key, color, title] of lines) {
    const series = api.addSeries(LineSeries, {
      color,
      lineWidth: 2,
      lineStyle: LineStyle.Dashed,
      pointMarkersVisible: true,
      pointMarkersRadius: 3,
      priceLineVisible: false,
      lastValueVisible: false,
      title,
    });
    series.setData(cone[key]);
  }
}

onMounted(build);
watch(() => [props.bars, props.overlays, props.panes, props.showPatterns, props.targets], build, {
  deep: false,
});
onBeforeUnmount(() => {
  chart?.remove();
  chart = null;
});

function paneLabel(pane: number): string {
  return pane === 0 ? "Price" : (props.panes[pane - 1]?.label ?? "");
}
</script>

<template>
  <div>
    <div class="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
      <span v-if="hoveredBar" class="font-mono text-slate-800">
        {{ hoveredBar.trade_date }} · O {{ formatValue(hoveredBar.open) }} H
        {{ formatValue(hoveredBar.high) }} L {{ formatValue(hoveredBar.low) }} C
        {{ formatValue(hoveredBar.close) }}
        <template v-if="hoveredBar.cdl_bullish || hoveredBar.cdl_bearish">
          ·
          <span title="Candlestick patterns on this bar">{{
            [hoveredBar.cdl_bullish, hoveredBar.cdl_bearish].filter(Boolean).join(" · ")
          }}</span>
        </template>
      </span>
    </div>
    <ul class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-700" aria-label="Legend">
      <li v-for="entry in legend" :key="entry.info.column" class="flex items-center gap-1">
        <span
          class="inline-block h-0.5 w-3 rounded"
          :style="{ backgroundColor: entry.color }"
          aria-hidden="true"
        />
        <span class="text-slate-500">{{ paneLabel(entry.pane) }} ·</span>
        {{ entry.info.label }}
        <span class="font-mono">{{
          formatValue(hovered[entry.info.column] ?? null, entry.info)
        }}</span>
        <InfoTip :info="entry.info" />
      </li>
    </ul>
    <div
      ref="container"
      class="w-full"
      :style="{ height: `${360 + panes.length * PANE_HEIGHT}px` }"
      role="img"
      :aria-label="`Candlestick chart with ${legend.length} indicator series`"
    />
  </div>
</template>
