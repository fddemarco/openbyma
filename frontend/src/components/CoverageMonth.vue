<script setup lang="ts">
import { computed } from "vue";
import type { CoverageDay, SourceDay } from "@/lib/api/client";
import { monthGrid } from "@/lib/calendar";
import { SOURCE_SHORT, STATUS } from "@/lib/coverage";

const props = defineProps<{
  year: number;
  month: number; // 1-12
  days: CoverageDay[];
  selected: string[];
  today?: string;
}>();
// `extend` is a shift-click: select the range from the previous anchor to this date.
const emit = defineEmits<{ select: [date: string, extend: boolean] }>();

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const byDate = computed(() => Object.fromEntries(props.days.map((d) => [d.date, d])));
const weeks = computed(() => monthGrid(props.year, props.month));
const selectedSet = computed(() => new Set(props.selected));

function line(s: SourceDay): string {
  const base = `${SOURCE_SHORT[s.source]}: ${STATUS[s.status].label}`;
  if (s.holiday) return `${base} (${s.holiday})`;
  if (s.status === "complete" || s.status === "partial") {
    return `${base}, ${s.tickers} of ~${s.expected} tickers`;
  }
  return base;
}

/** Full description for the hover tooltip and screen readers. */
function describe(date: string): string {
  const day = byDate.value[date];
  return day ? [date, ...day.sources.map(line)].join(" · ") : date;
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
          :title="describe(date)"
          :aria-label="describe(date)"
          :aria-selected="selectedSet.has(date)"
          :class="[
            'flex h-20 flex-col gap-1 rounded-md border p-1 text-left hover:ring-2 hover:ring-indigo-300',
            byDate[date]?.weekend ? 'border-slate-100 bg-slate-50' : 'border-slate-200 bg-white',
            selectedSet.has(date) ? 'ring-2 ring-indigo-600' : '',
          ]"
          @click="(event: MouseEvent) => emit('select', date, event.shiftKey)"
        >
          <span
            :class="[
              'font-semibold',
              byDate[date]?.weekend ? 'text-slate-400' : '',
              today === date ? 'underline' : '',
            ]"
            >{{ Number(date.slice(8)) }}</span
          >
          <span
            v-for="s in byDate[date]?.sources ?? []"
            :key="s.source"
            :data-part="s.source"
            :data-status="s.status"
            :class="['flex justify-between rounded px-1 tabular-nums', STATUS[s.status].cls]"
          >
            <span>{{ SOURCE_SHORT[s.source] }}</span>
            <span
              >{{ STATUS[s.status].icon
              }}<template v-if="s.status === 'complete' || s.status === 'partial'">
                {{ s.tickers }}</template
              ></span
            >
          </span>
        </button>
      </template>
    </template>
  </div>
</template>
