<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import StatusBadge from "@/admin/components/StatusBadge.vue";
import { api, errorMessage, type DailySchedule } from "@/admin/api/client";
import { formatMarketTime } from "@/admin/lib/schedule";

/** The daily chain after the BYMA close: when it runs next, the last outcome, Run now. */
const status = ref<DailySchedule | null>(null);
const error = ref<string | null>(null);

async function load() {
  const { data, error: requestError } = await api.GET("/api/schedule");
  error.value = requestError ? errorMessage(requestError) : null;
  status.value = data ?? null;
}

async function runNow() {
  const { data, error: requestError } = await api.POST("/api/schedule/run");
  error.value = requestError ? errorMessage(requestError) : null;
  if (data) await load();
}

onMounted(load);
</script>

<template>
  <section v-if="status" class="card space-y-2 text-sm" data-testid="daily-schedule">
    <div class="flex flex-wrap items-baseline gap-3">
      <h2 class="text-lg font-semibold">Daily update</h2>
      <p class="text-ink-2">
        BYMA candles, then <code>dbt build</code>, then the indicators. Users' alerts are checked by
        the weekly job (<code>make daily</code> locally).
      </p>
      <button class="btn btn-primary ml-auto" :disabled="status.running" @click="runNow">
        {{ status.running ? "Running\u2026" : "Run now" }}
      </button>
    </div>
    <p v-if="status.enabled" data-testid="next-run">
      Runs at {{ status.run_at }} (Buenos Aires) on BYMA trading days.
      <template v-if="status.next_run">Next: {{ formatMarketTime(status.next_run) }}.</template>
    </p>
    <p v-else class="text-ink-2">
      Not scheduled: set <code>DAILY_RUN_AT=18:30</code> in <code>.env</code> to run it after every
      close while the API is up, or call <code>uv run python -m scripts.load_byma daily</code> from
      cron.
    </p>
    <div v-if="status.last" data-testid="last-run">
      <p class="text-ink-2">
        Last run for {{ status.last.market_date }}:
        <StatusBadge :status="status.last.success ? 'success' : 'failed'" />
      </p>
      <ol class="mt-1 space-y-0.5">
        <li v-for="step in status.last.steps" :key="step.name" class="flex items-baseline gap-2">
          <StatusBadge v-if="step.status !== 'skipped'" :status="step.status" />
          <span v-else class="px-2 text-xs text-ink-3">skipped</span>
          <span class="font-medium">{{ step.name }}</span>
          <span class="text-ink-2">{{ step.detail }}</span>
        </li>
      </ol>
      <p class="text-xs text-ink-2">
        Each load is on the <RouterLink to="/runs" class="link">Runs</RouterLink> page, with its
        warnings.
      </p>
    </div>
    <p v-if="error" class="text-danger">{{ error }}</p>
  </section>
</template>
