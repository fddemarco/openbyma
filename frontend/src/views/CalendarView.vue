<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import CoverageMonth from "@/components/CoverageMonth.vue";
import RunWarnings from "@/components/RunWarnings.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import {
  api,
  errorMessage,
  type Calendar,
  type DayDetail,
  type SourceKey,
  type SyncStatus,
  type TickerDay,
} from "@/lib/api/client";
import { addMonths, daysInMonth, formatCompact, formatPct, isoDate } from "@/lib/calendar";
import { SOURCE_SHORT, STATUS, countStatuses, datesBetween, gapDates } from "@/lib/coverage";
import { formatDate } from "@/lib/format";

const route = useRoute();
const router = useRouter();
const now = new Date();
const todayIso = isoDate(now.getFullYear(), now.getMonth() + 1, now.getDate());

// Month and selection live in the URL (?month=2026-11&from=...&to=...) so views can be shared.
const ym = computed(() => {
  const m = /^(\d{4})-(\d{2})$/.exec(String(route.query.month ?? ""));
  return m
    ? { year: Number(m[1]), month: Number(m[2]) }
    : { year: now.getFullYear(), month: now.getMonth() + 1 };
});
const from = computed(() => (route.query.from ? String(route.query.from) : null));
const to = computed(() => (route.query.to ? String(route.query.to) : from.value));
const selection = computed(() =>
  from.value && to.value ? datesBetween(from.value, to.value) : [],
);
const range = computed(() =>
  selection.value.length
    ? { start: selection.value[0]!, end: selection.value[selection.value.length - 1]! }
    : null,
);

const calendar = ref<Calendar | null>(null);
const sync = ref<SyncStatus | null>(null);
const detail = ref<DayDetail | null>(null);
const detailSource = ref<SourceKey>("byma");
const error = ref<string | null>(null);
const notice = ref<string | null>(null);
const loading = ref(false);
const busy = ref(false);

const monthLabel = computed(() =>
  new Date(Date.UTC(ym.value.year, ym.value.month - 1, 1)).toLocaleString(undefined, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }),
);
const gaps = computed(() => (calendar.value ? gapDates(calendar.value.days) : []));

function go(query: Record<string, string | undefined>) {
  router.replace({ query: { ...route.query, ...query } });
}
function shiftMonth(delta: number) {
  const { year, month } = addMonths(ym.value.year, ym.value.month, delta);
  go({ month: `${year}-${String(month).padStart(2, "0")}`, from: undefined, to: undefined });
}
function select(date: string, extend: boolean) {
  if (extend && from.value) go({ to: date });
  else go({ from: date, to: undefined });
}
function selectGaps() {
  if (!gaps.value.length) return;
  go({ from: gaps.value[0], to: gaps.value[gaps.value.length - 1] });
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

async function loadSync() {
  const res = await api.GET("/api/sync");
  if (res.data) sync.value = res.data;
}

async function loadDay() {
  detail.value = null;
  if (!range.value || range.value.start !== range.value.end) return;
  const res = await api.GET("/api/calendar/{day}", {
    params: { path: { day: range.value.start }, query: { source: detailSource.value, top: 8 } },
  });
  if (res.error) error.value = errorMessage(res.error);
  else detail.value = res.data;
}

async function recoverHere(source: SourceKey) {
  const summary = calendar.value?.sources.find((s) => s.source === source);
  if (!range.value || !summary?.pipeline_id) return;
  busy.value = true;
  const res = await api.POST("/api/pipelines/{pipeline_id}/recover", {
    params: { path: { pipeline_id: summary.pipeline_id } },
    body: range.value,
  });
  busy.value = false;
  if (res.error) error.value = errorMessage(res.error);
  else {
    notice.value = `Recovery run #${res.data.id} for ${SOURCE_SHORT[source]} queued on this machine.`;
    await loadMonth();
  }
}

async function recoverOnGitHub() {
  if (!range.value) return;
  busy.value = true;
  const res = await api.POST("/api/sync/workflow", {
    body: { sources: "both", recover: range.value },
  });
  busy.value = false;
  if (res.error) error.value = errorMessage(res.error);
  else
    notice.value =
      "Recovery started on GitHub. It takes a few minutes; then pull the data to see it here.";
}

async function pullData() {
  busy.value = true;
  const res = await api.POST("/api/sync/pull");
  busy.value = false;
  if (res.error) error.value = errorMessage(res.error);
  else {
    notice.value = `Pulled ${res.data.tables.length} tables from the dataset.`;
    await loadMonth();
  }
}

onMounted(() => Promise.all([loadMonth(), loadSync(), loadDay()]));
watch(() => route.query.month, loadMonth);
watch([range, detailSource], loadDay);

const selectionSummary = computed(() => {
  const cal = calendar.value;
  if (!cal || !selection.value.length) return [];
  return cal.sources.map((s) => ({
    source: s,
    counts: countStatuses(cal.days, s.source, selection.value),
  }));
});

const tickerTables = computed(() => {
  const d = detail.value;
  if (!d) return [];
  return [
    { title: "Most traded (turnover)", rows: d.most_traded },
    { title: "Top gainers", rows: d.gainers },
    { title: "Top losers", rows: d.losers },
  ] satisfies { title: string; rows: TickerDay[] }[];
});
</script>

<template>
  <div class="space-y-4">
    <section class="card">
      <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-lg font-semibold">Data coverage</h2>
        <div class="flex items-center gap-2">
          <button class="btn" aria-label="Previous month" @click="shiftMonth(-1)">&lsaquo;</button>
          <span class="w-36 text-center font-medium">{{ monthLabel }}</span>
          <button class="btn" aria-label="Next month" @click="shiftMonth(1)">&rsaquo;</button>
          <button
            class="btn"
            @click="go({ month: todayIso.slice(0, 7), from: undefined, to: undefined })"
          >
            Today
          </button>
          <button v-if="sync?.dataset" class="btn" :disabled="busy" @click="pullData">
            Pull latest data
          </button>
        </div>
      </div>
      <p v-if="error" class="mb-2 text-sm text-red-600">{{ error }}</p>
      <p v-if="notice" class="mb-2 text-sm text-emerald-700" role="status">{{ notice }}</p>

      <dl v-if="calendar" class="mb-4 grid grid-cols-2 gap-3">
        <div
          v-for="s in calendar.sources"
          :key="s.source"
          class="rounded-md border border-slate-200 p-2"
          :data-source="s.source"
        >
          <dt class="text-xs text-slate-500">{{ s.label }}</dt>
          <dd class="text-sm">
            <span class="font-semibold"
              >{{ s.first_date ?? "&mdash;" }} &rarr; {{ s.last_date ?? "&mdash;" }}</span
            >
            <span class="text-slate-500"> &middot; ~{{ s.expected }} tickers a day</span>
          </dd>
          <dd class="mt-1 flex gap-3 text-xs">
            <span v-for="status in ['complete', 'partial', 'missing'] as const" :key="status">
              {{ STATUS[status].icon }} {{ s.counts[status] ?? 0 }} {{ STATUS[status].label }}
            </span>
            <span v-if="!s.pipeline_id" class="text-amber-700">no pipeline configured</span>
          </dd>
        </div>
      </dl>

      <CoverageMonth
        v-if="calendar"
        :year="ym.year"
        :month="ym.month"
        :days="calendar.days"
        :selected="selection"
        :today="todayIso"
        :class="{ 'opacity-60': loading }"
        @select="select"
      />

      <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-slate-600">
        <span v-for="(meta, status) in STATUS" :key="status" :class="['rounded px-1', meta.cls]">
          {{ meta.icon }} {{ meta.label }}
        </span>
        <span>Click a day; shift-click another to select a range.</span>
        <button v-if="gaps.length" class="btn" @click="selectGaps">
          Select the gaps ({{ gaps.length }} {{ gaps.length === 1 ? "day" : "days" }})
        </button>
      </div>
    </section>

    <section v-if="range" class="card" aria-label="Selection">
      <div class="mb-3 flex items-center justify-between">
        <h3 class="font-semibold">
          {{ range.start
          }}<template v-if="range.end !== range.start"> &rarr; {{ range.end }}</template>
          <span class="text-sm font-normal text-slate-500">
            ({{ selection.length }} {{ selection.length === 1 ? "day" : "days" }})</span
          >
        </h3>
        <button class="btn" @click="go({ from: undefined, to: undefined })">Close</button>
      </div>

      <div class="mb-4 grid grid-cols-2 gap-3">
        <div
          v-for="item in selectionSummary"
          :key="item.source.source"
          class="rounded-md border border-slate-200 p-2 text-sm"
        >
          <div class="mb-1 font-medium">{{ item.source.label }}</div>
          <div class="mb-2 flex flex-wrap gap-2 text-xs">
            <span
              v-for="(count, status) in item.counts"
              :key="status"
              :class="['rounded px-1', STATUS[status].cls]"
              >{{ STATUS[status].icon }} {{ count }} {{ STATUS[status].label }}</span
            >
          </div>
          <button
            class="btn"
            :disabled="busy || !item.source.pipeline_id"
            @click="recoverHere(item.source.source)"
          >
            Reload {{ SOURCE_SHORT[item.source.source] }} here
          </button>
        </div>
      </div>
      <div class="flex flex-wrap items-center gap-3 text-sm">
        <button class="btn" :disabled="busy || !sync?.workflow_dispatch" @click="recoverOnGitHub">
          Reload both on GitHub
        </button>
        <span class="text-xs text-slate-500">
          <template v-if="sync?.workflow_dispatch"
            >Runs the weekly workflow for this range and publishes the dataset.</template
          >
          <template v-else
            >Set GITHUB_DISPATCH_TOKEN in .env to start the workflow from here.</template
          >
          A reload merges rows and leaves the regular runs' progress untouched.
        </span>
      </div>

      <template v-if="range.start === range.end">
        <div class="mt-4 mb-2 flex items-center gap-2">
          <h4 class="text-sm font-medium">Movers</h4>
          <button
            v-for="key in ['byma', 'yahoo'] as const"
            :key="key"
            :class="['btn', detailSource === key ? 'ring-2 ring-indigo-600' : '']"
            :aria-pressed="detailSource === key"
            @click="detailSource = key"
          >
            {{ SOURCE_SHORT[key] }}
          </button>
        </div>
        <p v-if="!detail" class="text-sm text-slate-500">Loading&hellip;</p>
        <p v-else-if="!detail.most_traded.length" class="text-sm text-slate-500">
          No trades loaded for this day.
        </p>
        <div v-else class="grid grid-cols-3 gap-4">
          <div v-for="t in tickerTables" :key="t.title">
            <h5 class="mb-1 text-sm font-medium">{{ t.title }}</h5>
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
      </template>
    </section>

    <section v-if="calendar" class="card" aria-label="Runs">
      <h3 class="mb-2 font-semibold">Runs this month</h3>
      <p v-if="!calendar.runs.length" class="text-sm text-slate-500">
        No BYMA or Yahoo runs started this month.
      </p>
      <ul v-else class="space-y-2">
        <li
          v-for="r in calendar.runs"
          :key="r.id"
          class="rounded-md border border-slate-200 p-2 text-sm"
        >
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-slate-500">#{{ r.id }}</span>
            <span class="font-medium">{{ r.pipeline_name }}</span>
            <StatusBadge :status="r.status" />
            <span class="rounded bg-slate-100 px-1 text-xs">{{ r.trigger }}</span>
            <span v-if="r.recover_from" class="rounded bg-indigo-50 px-1 text-xs text-indigo-800"
              >reload {{ r.recover_from }} &rarr; {{ r.recover_to ?? "today" }}</span
            >
            <span class="text-slate-500">{{ formatDate(r.started_at) }}</span>
            <span class="text-slate-500">{{ r.rows_loaded ?? "&mdash;" }} rows</span>
            <RouterLink
              :to="{ path: '/runs', query: { pipeline_id: r.pipeline_id } }"
              class="text-indigo-600 hover:underline"
              >all runs &rarr;</RouterLink
            >
          </div>
          <pre
            v-if="r.error"
            class="mt-2 max-h-32 overflow-auto rounded bg-red-50 p-2 text-xs text-red-800"
            >{{ r.error.split("\n")[0] }}</pre>
          <RunWarnings v-if="r.warnings.length" :warnings="r.warnings" class="mt-2" />
        </li>
      </ul>
    </section>
  </div>
</template>
