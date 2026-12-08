<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import { api, errorMessage, type CedearMapping, type SyncReport } from "@/lib/api/client";

const rows = ref<CedearMapping[]>([]);
const error = ref<string | null>(null);
const report = ref<SyncReport | null>(null);
const syncing = ref(false);
const text = ref("");
const attentionOnly = ref(false);
const editing = ref<string | null>(null);
const draft = ref({ us_symbol: "", ratio: null as number | null });
const adding = ref({ byma_symbol: "", us_symbol: "", ratio: null as number | null });

// Rows a person should look at: no ratio, an estimated ratio, or a US ticker Yahoo lacks.
function needsAttention(row: CedearMapping): boolean {
  return (
    row.ratio === null ||
    row.ratio_estimated ||
    (report.value?.not_on_yahoo.includes(row.byma_symbol) ?? false)
  );
}

const shown = computed(() => {
  const query = text.value.trim().toUpperCase();
  return rows.value.filter(
    (row) =>
      (!attentionOnly.value || needsAttention(row)) &&
      (!query ||
        row.byma_symbol.includes(query) ||
        row.us_symbol.includes(query) ||
        (row.name ?? "").toUpperCase().includes(query)),
  );
});
const attentionCount = computed(() => rows.value.filter(needsAttention).length);

async function load() {
  const res = await api.GET("/api/cedears/mapping");
  if (res.data) rows.value = res.data;
  else error.value = "Could not load the mapping";
}

async function sync() {
  syncing.value = true;
  error.value = null;
  const res = await api.POST("/api/cedears/mapping/sync");
  syncing.value = false;
  if (res.data) {
    report.value = res.data;
    await load();
  } else error.value = "Sync failed: see data/logs/app.log";
}

function edit(row: CedearMapping) {
  editing.value = row.byma_symbol;
  draft.value = { us_symbol: row.us_symbol, ratio: row.ratio };
}

async function save(bymaSymbol: string, usSymbol: string, ratio: number | null) {
  error.value = null;
  const res = await api.PUT("/api/cedears/mapping/{byma_symbol}", {
    params: { path: { byma_symbol: bymaSymbol } },
    body: { us_symbol: usSymbol, ratio: ratio || null, ratio_estimated: false },
  });
  if (res.error) {
    error.value = errorMessage(res.error);
    return false;
  }
  editing.value = null;
  await load();
  return true;
}

async function add() {
  const { byma_symbol, us_symbol, ratio } = adding.value;
  if (!byma_symbol.trim() || !us_symbol.trim()) return;
  if (await save(byma_symbol.trim(), us_symbol, ratio)) {
    adding.value = { byma_symbol: "", us_symbol: "", ratio: null };
  }
}

async function remove(row: CedearMapping) {
  const res = await api.DELETE("/api/cedears/mapping/{byma_symbol}", {
    params: { path: { byma_symbol: row.byma_symbol } },
  });
  if (res.error) error.value = errorMessage(res.error);
  else await load();
}

onMounted(load);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">CEDEAR mapping</h1>
      <span class="text-sm text-slate-500">
        {{ rows.length }} CEDEARs &middot; {{ attentionCount }} need attention
      </span>
      <RouterLink to="/spreads" class="ml-auto text-sm text-indigo-600 hover:underline">
        Spreads &rarr;
      </RouterLink>
    </div>

    <section class="card space-y-2 text-sm">
      <p class="text-slate-600">
        Sync adds every CEDEAR on BYMA with the US ticker from BYMA's security profile and estimates
        each ratio from prices. Rows you edit become manual and syncs leave them alone. Ratios are
        CEDEARs per US share.
      </p>
      <div class="flex flex-wrap items-center gap-3">
        <button class="btn btn-primary" :disabled="syncing" @click="sync">
          {{ syncing ? "Syncing (the first sync takes minutes)..." : "Sync from BYMA" }}
        </button>
        <input v-model="text" class="input w-64" placeholder="Ticker or name" aria-label="Search" />
        <label class="flex items-center gap-1">
          <input v-model="attentionOnly" type="checkbox" /> Needs attention only
        </label>
      </div>
      <p v-if="report" class="text-slate-600" data-testid="sync-report">
        Added {{ report.added.length }}, updated {{ report.updated.length }}, kept
        {{ report.kept_manual.length }} manual.
        <template v-if="report.not_on_yahoo.length">
          Not in the Yahoo universe: {{ report.not_on_yahoo.join(", ") }}.
        </template>
      </p>
    </section>

    <p v-if="error" class="card text-sm text-red-600">{{ error }}</p>

    <section class="card overflow-x-auto">
      <table class="w-full text-sm">
        <thead class="text-left text-xs text-slate-500 uppercase">
          <tr>
            <th class="py-1">CEDEAR</th>
            <th>Name</th>
            <th>US ticker</th>
            <th class="text-right">Ratio</th>
            <th class="pl-4">Origin</th>
            <th />
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr>
            <td class="py-1">
              <input
                v-model="adding.byma_symbol"
                class="input w-24"
                placeholder="BYMA"
                aria-label="New CEDEAR"
              />
            </td>
            <td class="text-xs text-slate-500">Add one by hand</td>
            <td>
              <input
                v-model="adding.us_symbol"
                class="input w-24"
                placeholder="US"
                aria-label="New US ticker"
              />
            </td>
            <td class="text-right">
              <input
                v-model.number="adding.ratio"
                type="number"
                step="any"
                min="0"
                class="input w-20"
                aria-label="New ratio"
              />
            </td>
            <td />
            <td class="text-right"><button class="btn" @click="add">Add</button></td>
          </tr>
          <tr
            v-for="row in shown"
            :key="row.byma_symbol"
            :class="needsAttention(row) ? 'bg-amber-50' : ''"
          >
            <td class="py-1">
              <RouterLink
                :to="`/indicators/${row.byma_symbol}`"
                class="font-medium text-indigo-600 hover:underline"
                >{{ row.byma_symbol }}</RouterLink
              >
            </td>
            <td class="text-xs text-slate-500">{{ row.name }}</td>
            <template v-if="editing === row.byma_symbol">
              <td>
                <input v-model="draft.us_symbol" class="input w-24" aria-label="US ticker" />
              </td>
              <td class="text-right">
                <input
                  v-model.number="draft.ratio"
                  type="number"
                  step="any"
                  min="0"
                  class="input w-20"
                  aria-label="Ratio"
                />
              </td>
              <td />
              <td class="space-x-1 text-right whitespace-nowrap">
                <button
                  class="btn btn-primary"
                  @click="save(row.byma_symbol, draft.us_symbol, draft.ratio)"
                >
                  Save
                </button>
                <button class="btn" @click="editing = null">Cancel</button>
              </td>
            </template>
            <template v-else>
              <td>{{ row.us_symbol }}</td>
              <td class="text-right font-mono">
                <template v-if="row.ratio === null">&mdash;</template>
                <template v-else>
                  <span v-if="row.ratio_estimated" title="Estimated from prices">~</span
                  >{{ row.ratio }}
                </template>
              </td>
              <td class="pl-4 text-xs text-slate-500">{{ row.origin }}</td>
              <td class="space-x-1 text-right whitespace-nowrap">
                <button class="btn" @click="edit(row)">Edit</button>
                <button class="btn btn-danger" @click="remove(row)">Delete</button>
              </td>
            </template>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
