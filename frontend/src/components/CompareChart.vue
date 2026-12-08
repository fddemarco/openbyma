<script setup lang="ts">
import { CrosshairMode, LineSeries, createChart, type IChartApi } from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { CompareSeries } from "@/lib/api/client";
import { SERIES_COLOR } from "@/lib/spreads";

const props = defineProps<{ series: CompareSeries[] }>();
const container = ref<HTMLDivElement | null>(null);
let chart: IChartApi | null = null;

function build() {
  chart?.remove();
  chart = null;
  if (!container.value || !props.series.length) return;
  const api = createChart(container.value, {
    autoSize: true,
    layout: { background: { color: "#ffffff" }, textColor: "#475569", fontSize: 11 },
    grid: { vertLines: { color: "#f1f5f9" }, horzLines: { color: "#f1f5f9" } },
    crosshair: { mode: CrosshairMode.Normal },
  });
  chart = api;
  props.series.forEach((item, index) => {
    const line = api.addSeries(LineSeries, {
      color: SERIES_COLOR[item.key] ?? "#64748b",
      lineWidth: 2,
      lineStyle: index === 0 ? 0 : 2,
      title: item.label,
      priceLineVisible: false,
    });
    line.setData(item.points.map((point) => ({ time: point.trade_date, value: point.value })));
  });
  api.timeScale().fitContent();
}

onMounted(build);
watch(() => props.series, build);
onBeforeUnmount(() => chart?.remove());
</script>

<template>
  <div>
    <div ref="container" class="h-72 w-full" data-testid="compare-chart" />
    <ul class="mt-1 flex flex-wrap gap-4 text-xs text-slate-600">
      <li v-for="(item, index) in series" :key="item.key" class="flex items-center gap-1">
        <span
          class="inline-block w-5 border-t-2"
          :style="{
            borderColor: SERIES_COLOR[item.key] ?? '#64748b',
            borderStyle: index === 0 ? 'solid' : 'dashed',
          }"
        />
        {{ item.label }} ({{ item.currency }})
      </li>
    </ul>
  </div>
</template>
