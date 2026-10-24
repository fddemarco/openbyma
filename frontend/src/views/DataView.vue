<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, type Table, type TablePreview } from "@/lib/api/client";
import { formatCell } from "@/lib/format";

const tables = ref<Table[]>([]);
const selected = ref<Table | null>(null);
const preview = ref<TablePreview | null>(null);

async function loadTables() {
  tables.value = (await api.GET("/api/data/tables")).data ?? [];
}

async function select(t: Table) {
  selected.value = t;
  const { data } = await api.GET("/api/data/tables/{schema_name}/{table_name}", {
    params: { path: { schema_name: t.schema_name, table_name: t.table_name } },
  });
  preview.value = data ?? null;
}

onMounted(loadTables);
</script>

<template>
  <div class="grid gap-6 lg:grid-cols-4">
    <section class="card">
      <div class="mb-3 flex items-center justify-between">
        <h2 class="text-lg font-semibold">Tables</h2>
        <button class="btn" @click="loadTables">↻</button>
      </div>
      <p v-if="!tables.length" class="text-sm text-slate-500">Run a pipeline to load data.</p>
      <ul class="space-y-1 text-sm">
        <li v-for="t in tables" :key="`${t.schema_name}.${t.table_name}`">
          <button
            class="w-full rounded px-2 py-1 text-left hover:bg-slate-100"
            :class="{ 'bg-indigo-50 font-semibold': selected === t }"
            @click="select(t)"
          >
            <span class="text-slate-500">{{ t.schema_name }}.</span>{{ t.table_name }}
            <span class="float-right text-xs text-slate-400">{{ t.row_count }}</span>
          </button>
        </li>
      </ul>
    </section>
    <section class="card overflow-auto lg:col-span-3">
      <p v-if="!preview" class="text-sm text-slate-500">Select a table to preview.</p>
      <table v-else class="table font-mono text-xs">
        <thead>
          <tr>
            <th v-for="c in preview.columns" :key="c.name">
              {{ c.name }} <span class="font-normal text-slate-400">{{ c.data_type }}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, i) in preview.rows" :key="i">
            <td v-for="(cell, j) in row" :key="j">{{ formatCell(cell) }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
