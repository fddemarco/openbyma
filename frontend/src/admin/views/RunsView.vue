<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import RunWarnings from "@/admin/components/RunWarnings.vue";
import StatusBadge from "@/admin/components/StatusBadge.vue";
import { api, type Pipeline, type Run } from "@/admin/api/client";
import { formatDate, formatDuration } from "@/lib/format";

const route = useRoute();
const router = useRouter();
const runs = ref<Run[]>([]);
const pipelines = ref<Pipeline[]>([]);
const expanded = ref<number | null>(null);
let timer: ReturnType<typeof setTimeout> | undefined;

const pipelineId = computed(() =>
  route.query.pipeline_id ? Number(route.query.pipeline_id) : undefined,
);
const hasDetails = (r: Run) => Boolean(r.error) || r.warnings.length > 0;
const names = computed(() => Object.fromEntries(pipelines.value.map((p) => [p.id, p.name])));

async function load() {
  clearTimeout(timer);
  const { data } = await api.GET("/api/runs", {
    params: { query: { pipeline_id: pipelineId.value } },
  });
  runs.value = data ?? [];
  // Poll while anything is in flight.
  if (runs.value.some((r) => r.status === "pending" || r.status === "running")) {
    timer = setTimeout(load, 1500);
  }
}

function setFilter(event: Event) {
  const value = (event.target as HTMLSelectElement).value;
  router.replace({ query: value ? { pipeline_id: value } : {} });
}

onMounted(async () => {
  pipelines.value = (await api.GET("/api/pipelines")).data ?? [];
  await load();
});
onUnmounted(() => clearTimeout(timer));
watch(pipelineId, load);
</script>

<template>
  <section class="card">
    <div class="mb-3 flex items-center justify-between">
      <h2 class="text-lg font-semibold">Runs</h2>
      <div class="flex gap-2">
        <select class="input w-48" :value="pipelineId ?? ''" @change="setFilter">
          <option value="">All pipelines</option>
          <option v-for="p in pipelines" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
        <button class="btn" @click="load">Refresh</button>
      </div>
    </div>
    <p v-if="!runs.length" class="text-sm text-ink-2">No runs yet.</p>
    <table v-else class="table">
      <thead>
        <tr>
          <th>#</th>
          <th>Pipeline</th>
          <th>Status</th>
          <th>Started</th>
          <th>Duration</th>
          <th>Rows</th>
          <th>Logs</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="r in runs" :key="r.id">
          <tr
            :class="{ 'cursor-pointer hover:bg-sunken': hasDetails(r) }"
            @click="expanded = expanded === r.id ? null : r.id"
          >
            <td>{{ r.id }}</td>
            <td>{{ names[r.pipeline_id] ?? r.pipeline_id }}</td>
            <td class="whitespace-nowrap">
              <StatusBadge :status="r.status" />
              <span
                v-if="r.warnings.length"
                class="ml-1 rounded-full bg-warn-soft px-2 py-0.5 text-xs font-medium text-warn"
                :title="`${r.warnings.length} warning(s), click to expand`"
                >⚠ {{ r.warnings.length }}</span
              >
            </td>
            <td>{{ formatDate(r.started_at) }}</td>
            <td>{{ r.started_at ? formatDuration(r.started_at, r.finished_at) : "—" }}</td>
            <td>{{ r.rows_loaded ?? "\u2014" }}</td>
            <td>
              <a
                v-if="r.logs_url"
                :href="r.logs_url"
                target="_blank"
                rel="noopener"
                class="text-accent hover:underline"
                data-testid="run-logs"
                title="This run's logs in Google Cloud"
                @click.stop
                >Logs</a
              >
            </td>
          </tr>
          <tr v-if="expanded === r.id && hasDetails(r)">
            <td colspan="7" class="space-y-2">
              <pre
                v-if="r.error"
                class="max-h-64 overflow-auto rounded bg-danger-soft p-2 text-xs text-danger"
                >{{ r.error }}</pre>
              <RunWarnings v-if="r.warnings.length" :warnings="r.warnings" />
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </section>
</template>
