<script setup lang="ts">
import { LineSeries, createChart, type IChartApi } from "lightweight-charts";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { CurvePoint } from "@/user/api/client";
import { activeTheme, chartChrome, chartPalette } from "@/lib/theme";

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
    ...chartChrome(),
    localization: { priceFormatter: (value: number) => `${value.toFixed(0)}%` },
  });
  chart = api;
  const series = api.addSeries(LineSeries, {
    color: chartPalette().down,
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
watch(() => [props.points, activeTheme.value], build);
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
