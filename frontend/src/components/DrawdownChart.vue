<script setup lang="ts">
import { LineSeries, createChart, type IChartApi } from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { CurvePoint } from "@/lib/api/client";
import { DOWN_COLOR } from "@/lib/indicators";

/** The fall from the previous high over the replay ("underwater" curve), in percent. */
const props = defineProps<{ points: CurvePoint[] }>();

const container = ref<HTMLDivElement | null>(null);
let chart: IChartApi | null = null;

function build() {
  chart?.remove();
  chart = null;
  if (!container.value || !props.points.length) return;
  const api = createChart(container.value, {
    autoSize: true,
    layout: { background: { color: "#ffffff" }, textColor: "#475569", fontSize: 11 },
    grid: { vertLines: { color: "#f1f5f9" }, horzLines: { color: "#f1f5f9" } },
    localization: { priceFormatter: (value: number) => `${value.toFixed(0)}%` },
  });
  chart = api;
  const series = api.addSeries(LineSeries, {
    color: DOWN_COLOR,
    lineWidth: 1,
    priceLineVisible: false,
    lastValueVisible: false,
  });
  series.setData(
    props.points.map((point) => ({ time: point.trade_date, value: point.value * 100 })),
  );
  api.timeScale().fitContent();
}

onMounted(build);
watch(() => props.points, build);
onBeforeUnmount(() => chart?.remove());
</script>

<template>
  <div
    ref="container"
    class="h-36 w-full"
    role="img"
    aria-label="Drawdown: fall from the previous high, in percent"
  />
</template>
