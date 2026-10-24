<script setup lang="ts">
import { computed } from "vue";
import type { CalendarDay } from "@/lib/api/client";
import { SHADES, formatPct, monthGrid, shadeBucket } from "@/lib/calendar";

const props = defineProps<{
  year: number;
  month: number; // 1-12
  days: CalendarDay[];
  maxTraded: number;
  selected?: string | null;
  today?: string;
}>();
const emit = defineEmits<{ select: [date: string] }>();

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const byDate = computed(() => Object.fromEntries(props.days.map((d) => [d.date, d])));
const weeks = computed(() => monthGrid(props.year, props.month));

function shade(day: CalendarDay | undefined) {
  return SHADES[day ? shadeBucket(day.traded, props.maxTraded) : 0];
}

/** Full description for the hover tooltip and screen readers. */
function describe(date: string, day: CalendarDay | undefined): string {
  if (!day) return date;
  const parts = [date + (day.weekend ? " (weekend)" : "")];
  if (day.tickers) parts.push(`${day.traded} of ${day.tickers} tickers traded`);
  else if (!day.weekend) parts.push("no candles");
  if (day.index_break) parts.push("Merval: series break (rebase?)");
  else if (day.index_change !== null) parts.push(`Merval ${formatPct(day.index_change)}`);
  if (day.snapshots) parts.push(`${day.snapshots} snapshot(s)`);
  if (day.runs) {
    const ok = day.runs - day.runs_failed;
    parts.push(
      `${day.runs} run(s): ${ok} ok, ${day.runs_failed} failed, ` +
        `${day.runs_with_warnings} with warnings`,
    );
  }
  return parts.join(" · ");
}
</script>

<template>
  <div class="grid grid-cols-7 gap-1 text-xs" role="grid" :aria-label="`${year}-${month}`">
    <div
      v-for="w in WEEKDAYS"
      :key="w"
      class="pb-1 text-center font-medium text-slate-500"
      role="columnheader"
    >
      {{ w }}
    </div>
    <template v-for="(week, wi) in weeks" :key="wi">
      <template v-for="(date, di) in week" :key="date ?? `pad-${wi}-${di}`">
        <div v-if="!date" aria-hidden="true" />
        <button
          v-else
          type="button"
          role="gridcell"
          :data-date="date"
          :title="describe(date, byDate[date])"
          :aria-label="describe(date, byDate[date])"
          :aria-selected="selected === date"
          :class="[
            'flex h-20 flex-col justify-between rounded-md border p-1 text-left transition-shadow hover:ring-2 hover:ring-indigo-300',
            byDate[date]?.weekend && !byDate[date]?.tickers
              ? 'border-slate-100 bg-slate-50 text-slate-400'
              : 'border-slate-200',
            selected === date ? 'ring-2 ring-indigo-600' : '',
          ]"
          :style="
            byDate[date]?.traded
              ? { background: shade(byDate[date]).bg, color: shade(byDate[date]).ink }
              : {}
          "
          @click="emit('select', date)"
        >
          <div class="flex items-start justify-between">
            <span :class="['font-semibold', today === date ? 'underline' : '']">{{
              Number(date.slice(8))
            }}</span>
            <span v-if="byDate[date]?.traded" class="tabular-nums" data-part="traded">{{
              byDate[date]?.traded
            }}</span>
          </div>
          <div class="tabular-nums" data-part="index">
            <template v-if="byDate[date]?.index_break">⤓ break</template>
            <template v-else-if="byDate[date]?.index_change != null">
              {{ (byDate[date]?.index_change ?? 0) >= 0 ? "▲" : "▼" }}
              {{ formatPct(byDate[date]?.index_change) }}
            </template>
          </div>
          <div v-if="byDate[date]?.runs || byDate[date]?.snapshots" class="flex flex-wrap gap-0.5">
            <span
              v-if="(byDate[date]?.runs ?? 0) - (byDate[date]?.runs_failed ?? 0) > 0"
              class="rounded bg-white/90 px-1 text-[10px] font-medium text-emerald-800"
              data-part="ok"
              >✓{{ (byDate[date]?.runs ?? 0) - (byDate[date]?.runs_failed ?? 0) }}</span
            >
            <span
              v-if="byDate[date]?.runs_failed"
              class="rounded bg-white/90 px-1 text-[10px] font-medium text-red-700"
              data-part="failed"
              >✕{{ byDate[date]?.runs_failed }}</span
            >
            <span
              v-if="byDate[date]?.runs_with_warnings"
              class="rounded bg-white/90 px-1 text-[10px] font-medium text-amber-800"
              data-part="warnings"
              >⚠{{ byDate[date]?.runs_with_warnings }}</span
            >
            <span
              v-if="byDate[date]?.snapshots"
              class="rounded bg-white/90 px-1 text-[10px] font-medium text-slate-700"
              data-part="snapshots"
              >◷{{ byDate[date]?.snapshots }}</span
            >
          </div>
        </button>
      </template>
    </template>
  </div>
</template>
