<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import DailySchedule from "@/admin/components/DailySchedule.vue";
import { api, errorMessage, type Pipeline } from "@/admin/api/client";

const router = useRouter();
const pipelines = ref<Pipeline[]>([]);
const sources = ref<string[]>([]);
const error = ref<string | null>(null);
const editingId = ref<number | null>(null);

const emptyForm = () => ({
  name: "",
  source: sources.value[0] ?? "",
  dataset: "raw",
  params: "{}",
});
const form = reactive(emptyForm());

async function load() {
  const [p, s] = await Promise.all([api.GET("/api/pipelines"), api.GET("/api/pipelines/sources")]);
  pipelines.value = p.data ?? [];
  sources.value = s.data ?? [];
  if (!form.source) form.source = sources.value[0] ?? "";
}

function resetForm() {
  editingId.value = null;
  Object.assign(form, emptyForm());
}

function edit(p: Pipeline) {
  editingId.value = p.id;
  Object.assign(form, {
    name: p.name,
    source: p.source,
    dataset: p.dataset,
    params: JSON.stringify(p.params ?? {}, null, 2),
  });
}

async function save() {
  error.value = null;
  let params: Record<string, unknown>;
  try {
    params = JSON.parse(form.params || "{}");
  } catch {
    error.value = "Params must be valid JSON";
    return;
  }
  const body = { name: form.name, source: form.source, dataset: form.dataset, params };
  const res = editingId.value
    ? await api.PATCH("/api/pipelines/{pipeline_id}", {
        params: { path: { pipeline_id: editingId.value } },
        body,
      })
    : await api.POST("/api/pipelines", { body });
  if (res.error) {
    error.value = errorMessage(res.error);
    return;
  }
  resetForm();
  await load();
}

async function toggle(p: Pipeline) {
  await api.PATCH("/api/pipelines/{pipeline_id}", {
    params: { path: { pipeline_id: p.id } },
    body: { enabled: !p.enabled },
  });
  await load();
}

async function remove(p: Pipeline) {
  if (!confirm(`Delete pipeline "${p.name}" and its run history?`)) return;
  await api.DELETE("/api/pipelines/{pipeline_id}", { params: { path: { pipeline_id: p.id } } });
  await load();
}

async function run(p: Pipeline) {
  const res = await api.POST("/api/pipelines/{pipeline_id}/run", {
    params: { path: { pipeline_id: p.id } },
  });
  if (res.error) error.value = errorMessage(res.error);
  else router.push({ path: "/runs", query: { pipeline_id: p.id } });
}

onMounted(load);
</script>

<template>
  <div class="grid gap-6 lg:grid-cols-3">
    <DailySchedule class="lg:col-span-3" />
    <section class="card lg:col-span-2">
      <h2 class="mb-3 text-lg font-semibold">Pipelines</h2>
      <p v-if="!pipelines.length" class="text-sm text-ink-2">
        No pipelines yet. Create one &#x2192;
      </p>
      <table v-else class="table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Source</th>
            <th>Dataset</th>
            <th>Enabled</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in pipelines" :key="p.id">
            <td class="font-medium">{{ p.name }}</td>
            <td>
              <code>{{ p.source }}</code>
            </td>
            <td>{{ p.dataset }}</td>
            <td>
              <input type="checkbox" :checked="p.enabled" @change="toggle(p)" />
            </td>
            <td class="flex justify-end gap-2">
              <button class="btn btn-primary" :disabled="!p.enabled" @click="run(p)">Run</button>
              <button class="btn" @click="edit(p)">Edit</button>
              <button class="btn btn-danger" @click="remove(p)">Delete</button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="card">
      <h2 class="mb-3 text-lg font-semibold">{{ editingId ? "Edit pipeline" : "New pipeline" }}</h2>
      <form class="space-y-3" @submit.prevent="save">
        <label class="block text-sm">
          Name
          <input v-model="form.name" class="input" required />
        </label>
        <label class="block text-sm">
          Source
          <select v-model="form.source" class="input" required>
            <option v-for="s in sources" :key="s" :value="s">{{ s }}</option>
          </select>
        </label>
        <label class="block text-sm">
          Dataset (DuckDB schema)
          <input v-model="form.dataset" class="input" required />
        </label>
        <label class="block text-sm">
          Params (JSON, passed to the source)
          <textarea v-model="form.params" class="input num" rows="4" />
        </label>
        <p v-if="error" class="text-sm text-danger">{{ error }}</p>
        <div class="flex gap-2">
          <button class="btn btn-primary" type="submit">{{ editingId ? "Save" : "Create" }}</button>
          <button v-if="editingId" class="btn" type="button" @click="resetForm">Cancel</button>
        </div>
      </form>
    </section>
  </div>
</template>
