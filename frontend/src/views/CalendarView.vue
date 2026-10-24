<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import CalendarMonth from "@/components/CalendarMonth.vue";
import RunWarnings from "@/components/RunWarnings.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { api, errorMessage, type Calendar, type DayDetail, type TickerDay } from "@/lib/api/client";
import {
  SHADES,
  addMonths,
  bucketRanges,
  daysInMonth,
  formatCompact,
  formatPct,
  isoDate,
} from "@/lib/calendar";
import { formatDate } from "@/lib/format";

const route = useRoute();
const router = useRouter();
const now = new Date();
const todayIso = isoDate(now.getFullYear(), now.getMonth() + 1, now.getDate());

// Month and selected day live in the URL (?month=2026-10&day=2026-10-22) so views can be shared.
const ym = computed(() => {
  const m = /^(\d{4})-(\d{2})$/.exec(String(route.query.month ?? ""));
  return m
    ? { year: Number(m[1]), month: Number(m[2]) }
    : { year: now.getFullYear(), month: now.getMonth() + 1 };
});
const selected = computed(() => (route.query.day ? String(route.query.day) : null));

const calendar = ref<Calendar | null>(null);
const detail = ref<DayDetail | null>(null);
const error = ref<string | null>(null);
const loading = ref(false);

const monthLabel = computed(() =>
  new Date(Date.UTC(ym.value.year, ym.value.month - 1, 1)).toLocaleString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }),
);
const legend = computed(() => bucketRanges(calendar.value?.max_traded ?? 0));

function go(query: Record<string, string | undefined>) {
  router.replace({ query: { ...route.query, ...query } });
}
function shiftMonth(delta: number) {
  const { year, month } = addMonths(ym.value.year, ym.value.month, delta);
  go({ month: `${year}-${String(month).padStart(2, "0")}`, day: undefined });
}
function goToday() {
  go({ month: todayIso.slice(0, 7), day: todayIso });
}

async function loadMonth() {
  loading.value = true;
  const { year, month } = ym.value;
  const res = await api.GET("/api/calendar", {
    params: {
      query: {
        start: isoDate(year, month, 1),
        end: isoDate(year, month, daysInMonth(year, month)),
      },
    },
  });
  loading.value = false;
  if (res.error) error.value = errorMessage(res.error);
  else {
    error.value = null;
    calendar.value = res.data;
  }
}

async function loadDay() {
  detail.value = null;
  if (!selected.value) return;
  const res = await api.GET("/api/calendar/{day}", {
    params: { path: { day: selected.value }, query: { top: 8 } },
  });
  if (res.error) error.value = errorMessage(res.error);
  else detail.value = res.data;
}

onMounted(() => Promise.all([loadMonth(), loadDay()]));
watch(() => route.query.month, loadMonth);
watch(selected, loadDay);

const tickerTables = computed(() => {
  const d = detail.value;
  if (!d) return [];
  return [
    { title: "Most traded (ARS turnover)", rows: d.most_traded },
    { title: "Top gainers", rows: d.gainers },
    { title: "Top losers", rows: d.losers },
  ] satisfies { title: string; rows: TickerDay[] }[];
});
</script>

<template>
  <div class="space-y-4">
    <section class="card">
      <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-lg font-semibold">Data calendar</h2>
        <div class="flex items-center gap-2">
          <button class="btn" aria-label="Previous month" @click="shiftMonth(-1)">‹</button>
          <span class="w-36 text-center font-medium">{{ monthLabel }}</span>
          <button class="btn" aria-label="Next month" @click="shiftMonth(1)">›</button>
          <button class="btn" @click="goToday">Today</button>
        </div>
      </div>
      <p v-if="error" class="mb-2 text-sm text-red-600">{{ error }}</p>

      <!-- Summary for the month shown (date coverage is for the whole dataset). -->
      <dl v-if="calendar" class="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <div class="rounded-md border border-slate-200 p-2">
          <dt class="text-xs text-slate-500">Candle coverage</dt>
          <dd class="text-sm font-semibold">
            {{ calendar.summary.first_date ?? "—" }} → {{ calendar.summary.last_date ?? "—" }}
          </dd>
        </div>
        <div class="rounded-md border border-slate-200 p-2">
          <dt class="text-xs text-slate-500">Trading days this month</dt>
          <dd class="text-xl font-semibold tabular-nums">{{ calendar.summary.trading_days }}</dd>
        </div>
        <div class="rounded-md border border-slate-200 p-2">
          <dt class="text-xs text-slate-500">Tickers / bars</dt>
          <dd class="text-xl font-semibold tabular-nums">
            {{ calendar.summary.tickers }}
            <span class="text-sm font-normal text-slate-500"
              >/ {{ formatCompact(calendar.summary.bars) }}</span
            >
          </dd>
        </div>
        <div class="rounded-md border border-slate-200 p-2">
          <dt class="text-xs text-slate-500">Snapshots</dt>
          <dd class="text-xl font-semibold tabular-nums">{{ calendar.summary.snapshots }}</dd>
        </div>
        <div class="rounded-md border border-slate-200 p-2">
          <dt class="text-xs text-slate-500">Runs (✕ failed · ⚠ warnings)</dt>
          <dd class="text-xl font-semibold tabular-nums">
            {{ calendar.summary.runs }}
            <span class="text-sm font-normal text-slate-500"
              >✕{{ calendar.summary.runs_failed }} · ⚠{{
                calendar.summary.runs_with_warnings
              }}</span
            >
          </dd>
        </div>
        <div class="rounded-md border border-slate-200 p-2">
          <dt class="text-xs text-slate-500">Last successful run</dt>
          <dd class="text-sm font-semibold">{{ formatDate(calendar.summary.last_success_at) }}</dd>
        </div>
      </dl>

      <CalendarMonth
        v-if="calendar"
        :year="ym.year"
        :month="ym.month"
        :days="calendar.days"
        :max-traded="calendar.max_traded"
        :selected="selected"
        :today="todayIso"
        :class="{ 'opacity-60': loading }"
        @select="(d: string) => go({ day: d })"
      />

      <!-- Legend: shade = tickers traded; glyphs = runs/snapshots; text = Merval day move. -->
      <div class="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-slate-600">
        <div v-if="legend.length" class="flex items-center gap-1">
          <span>Tickers traded:</span>
          <span v-for="(range, i) in legend" :key="range" class="flex items-center gap-1">
            <span
              class="inline-block h-3 w-5 rounded-sm"
              :style="{ background: SHADES[i + 1]!.bg }"
            />
            {{ range }}
          </span>
        </div>
        <span>▲▼ Merval day change · ⤓ series break</span>
        <span>✓ runs ok · ✕ failed · ⚠ with warnings · ◷ snapshots</span>
        <span class="flex items-center gap-1"
          ><span class="inline-block h-3 w-5 rounded-sm border border-slate-100 bg-slate-50" />
          weekend</span
        >
      </div>
    </section>

    <section v-if="selected" class="card">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="font-semibold">{{ selected }}</h3>
        <button class="btn" @click="go({ day: undefined })">Close</button>
      </div>
      <p v-if="!detail" class="text-sm text-slate-500">Loading…</p>
      <template v-else>
        <p class="mb-3 text-sm text-slate-600">
          <template v-if="detail.day.tickers">
            {{ detail.day.traded }} of {{ detail.day.tickers }} tickers traded.
          </template>
          <template v-else
            >No candles for this day{{ detail.day.weekend ? " (weekend)" : "" }}.</template
          >
          <template v-if="detail.day.index_break">
            Merval: series break (rebase or glitch).</template
          >
          <template v-else-if="detail.day.index_change !== null">
            Merval {{ formatPct(detail.day.index_change) }} (close
            {{ detail.day.index_close?.toLocaleString() }}).
          </template>
          <template v-if="detail.day.snapshots"> {{ detail.day.snapshots }} snapshot(s).</template>
        </p>

        <div v-if="detail.day.tickers" class="mb-4 grid gap-4 md:grid-cols-3">
          <div v-for="t in tickerTables" :key="t.title">
            <h4 class="mb-1 text-sm font-medium">{{ t.title }}</h4>
            <p v-if="!t.rows.length" class="text-xs text-slate-500">None.</p>
            <table v-else class="table">
              <thead>
                <tr>
                  <th>Ticker</th>
                  <th class="text-right">Close</th>
                  <th class="text-right">Chg</th>
                  <th class="text-right">Turnover</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in t.rows" :key="r.symbol">
                  <td class="font-mono">
                    {{ r.symbol }}
                    <span
                      v-if="r.currency && r.currency !== 'ARS'"
                      class="text-xs text-slate-500"
                      >{{ r.currency }}</span
                    >
                  </td>
                  <td class="text-right tabular-nums">{{ r.close.toLocaleString() }}</td>
                  <td class="text-right tabular-nums">{{ formatPct(r.change) }}</td>
                  <td class="text-right tabular-nums">{{ formatCompact(r.turnover) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <h4 class="mb-1 text-sm font-medium">Pipeline runs</h4>
        <p v-if="!detail.runs.length" class="text-xs text-slate-500">No runs this day.</p>
        <ul v-else class="space-y-2">
          <li
            v-for="r in detail.runs"
            :key="r.id"
            class="rounded-md border border-slate-200 p-2 text-sm"
          >
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-slate-500">#{{ r.id }}</span>
              <span class="font-medium">{{
                detail.pipeline_names[r.pipeline_id] ?? r.pipeline_id
              }}</span>
              <StatusBadge :status="r.status" />
              <span class="text-slate-500">{{ formatDate(r.started_at) }}</span>
              <span class="text-slate-500">{{ r.rows_loaded ?? "—" }} rows</span>
              <RouterLink
                :to="{ path: '/runs', query: { pipeline_id: r.pipeline_id } }"
                class="text-indigo-600 hover:underline"
                >runs →</RouterLink
              >
            </div>
            <pre
              v-if="r.error"
              class="mt-2 max-h-32 overflow-auto rounded bg-red-50 p-2 text-xs text-red-800"
              >{{ r.error.split("\n")[0] }}</pre>
            <RunWarnings v-if="r.warnings.length" :warnings="r.warnings" class="mt-2" />
          </li>
        </ul>
      </template>
    </section>
  </div>
</template>
