<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";
import AddAlert from "@/user/components/AddAlert.vue";
import { formatRuleValue, loadAlertOptions, ruleTarget } from "@/user/lib/alerts";
import {
  api,
  errorMessage,
  type AlertCheck,
  type AlertEvent,
  type AlertOptions,
  type AlertRule,
  type Market,
} from "@/user/api/client";
import { formatDate } from "@/lib/format";

const CHANNEL_LABELS: Record<string, string> = { email: "email", telegram: "Telegram" };

const options = ref<AlertOptions | null>(null);
const rules = ref<AlertRule[]>([]);
const events = ref<AlertEvent[]>([]);
const error = ref<string | null>(null);
const checking = ref(false);
const sendFired = ref(false);
function channelText(channels: string[]): string {
  return channels.map((channel) => CHANNEL_LABELS[channel] ?? channel).join(" and ");
}
const channelNames = computed(() => channelText(options.value?.channels ?? []));
const lastCheck = ref<AlertCheck | null>(null);
const symbol = ref("");
const market = ref<Market>("byma");

const infos = computed(
  () => new Map(options.value?.conditions.map((info) => [info.condition, info])),
);
const unseen = computed(() => events.value.filter((event) => !event.seen).length);

async function load() {
  const [loaded, rulesResponse, eventsResponse] = await Promise.all([
    loadAlertOptions(true),
    api.GET("/api/alerts/rules"),
    api.GET("/api/alerts/events", { params: { query: { limit: 200 } } }),
  ]);
  options.value = loaded;
  rules.value = rulesResponse.data ?? [];
  events.value = eventsResponse.data ?? [];
  error.value = rulesResponse.data ? null : "Could not load the alert rules.";
}

async function check() {
  checking.value = true;
  const { data, error: requestError } = await api.POST("/api/alerts/check", {
    params: { query: { send: sendFired.value } },
  });
  checking.value = false;
  if (requestError) error.value = errorMessage(requestError);
  lastCheck.value = data ?? null;
  await load();
}

async function markSeen() {
  await api.POST("/api/alerts/events/seen", { body: null });
  await load();
}

async function update(rule: AlertRule, change: Partial<AlertRule>) {
  const body = { ...rule, ...change };
  const { error: requestError } = await api.PUT("/api/alerts/rules/{rule_id}", {
    params: { path: { rule_id: rule.id } },
    body,
  });
  if (requestError) error.value = errorMessage(requestError);
  await load();
}

async function remove(rule: AlertRule) {
  await api.DELETE("/api/alerts/rules/{rule_id}", { params: { path: { rule_id: rule.id } } });
  await load();
}

function link(event: AlertEvent): string | null {
  return event.condition === "strategy_failed"
    ? `/strategies/${event.symbol}`
    : `/indicators/${event.symbol}?tab=summary`;
}

onMounted(load);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center gap-3">
      <h1 class="text-xl font-semibold">Alerts</h1>
      <p class="text-sm text-ink-2">
        Rules on <RouterLink to="/instruments" class="link">My instruments</RouterLink> and your
        saved strategies. An alert fires once, when its rule starts to hold.
      </p>
      <div class="ml-auto flex items-center gap-3">
        <label v-if="options?.channels.length" class="flex items-center gap-1 text-sm text-ink-2">
          <input v-model="sendFired" type="checkbox" /> Send what fires by {{ channelNames }}
        </label>
        <button class="btn btn-primary" :disabled="checking" @click="check">
          {{ checking ? "Checking\u2026" : "Check now" }}
        </button>
      </div>
    </div>

    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>
    <p v-if="lastCheck" class="card text-sm" role="status">
      Checked {{ lastCheck.rules }} rules: {{ lastCheck.fired.length }} new alert{{
        lastCheck.fired.length === 1 ? "" : "s"
      }}<template v-if="lastCheck.sent"
        >, {{ lastCheck.sent }} sent by {{ channelText(lastCheck.channels) }}</template
      >.
    </p>

    <section class="card space-y-2 text-sm">
      <div class="flex items-center gap-3">
        <h2 class="font-semibold">Fired</h2>
        <span v-if="unseen" class="text-xs text-ink-2">{{ unseen }} new</span>
        <button v-if="unseen" class="btn ml-auto px-2 py-0.5 text-xs" @click="markSeen">
          Mark all seen
        </button>
      </div>
      <ul v-if="events.length" class="divide-y divide-line-soft" data-testid="events">
        <li v-for="event in events" :key="event.id" class="flex items-baseline gap-3 py-1.5">
          <span
            class="w-10 shrink-0 text-xs font-semibold"
            :class="event.seen ? 'text-ink-3' : 'text-accent'"
            >{{ event.seen ? "" : "New" }}</span
          >
          <span class="w-24 shrink-0 num text-xs text-ink-2">{{ event.market_date ?? "" }}</span>
          <span class="min-w-0 flex-1">{{ event.message }}</span>
          <RouterLink v-if="link(event)" :to="link(event)!" class="link shrink-0 text-xs"
            >Open &rarr;</RouterLink
          >
        </li>
      </ul>
      <p v-else class="text-ink-2">
        No alert has fired yet. Add rules below, then check them (the weekly run checks them too).
      </p>
    </section>

    <section class="card space-y-3 text-sm">
      <div class="flex flex-wrap items-end gap-2">
        <h2 class="mr-auto font-semibold">Rules</h2>
        <label class="flex flex-col gap-1" for="alert-symbol">
          <span class="text-xs text-ink-2">Instrument (blank: all my instruments)</span>
          <input id="alert-symbol" v-model="symbol" class="input w-48" placeholder="GGAL" />
        </label>
        <label class="flex flex-col gap-1" for="alert-market">
          <span class="text-xs text-ink-2">Market</span>
          <select id="alert-market" v-model="market" class="input">
            <option value="byma">BYMA (pesos)</option>
            <option value="us">US (dollars)</option>
          </select>
        </label>
        <AddAlert
          :symbol="symbol.trim().toUpperCase() || undefined"
          :market="market"
          origin="alerts"
          @added="load"
        />
        <template v-for="strategy in options?.strategies ?? []" :key="strategy.key">
          <AddAlert
            :strategy-key="strategy.key"
            :strategy-name="strategy.name"
            origin="alerts"
            :button-label="`Alert on ${strategy.name}`"
            @added="load"
          />
        </template>
      </div>
      <table class="table" data-testid="rules">
        <thead>
          <tr>
            <th>Rule</th>
            <th>On</th>
            <th>Holds now</th>
            <th
              title="Send this rule's alerts by email and Telegram, and list them in the weekly email"
            >
              Send
            </th>
            <th>Enabled</th>
            <th>Last check</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="rule in rules" :key="rule.id" :class="rule.enabled ? '' : 'text-ink-3'">
            <td>
              <p class="font-medium">
                {{ infos.get(rule.condition)?.label ?? rule.condition }}
                <span class="num">{{
                  formatRuleValue(infos.get(rule.condition), rule.value)
                }}</span>
              </p>
              <p class="text-xs text-ink-2">{{ rule.name }}</p>
            </td>
            <td>{{ ruleTarget(rule) }}</td>
            <td class="text-xs">{{ rule.holding.join(", ") || "-" }}</td>
            <td>
              <input
                type="checkbox"
                :checked="rule.email"
                :aria-label="`Send ${rule.name}`"
                @change="update(rule, { email: !rule.email })"
              />
            </td>
            <td>
              <input
                type="checkbox"
                :checked="rule.enabled"
                :aria-label="`Enable ${rule.name}`"
                @change="update(rule, { enabled: !rule.enabled })"
              />
            </td>
            <td class="text-xs text-ink-2">
              {{ rule.checked_at ? formatDate(rule.checked_at) : "never" }}
            </td>
            <td class="text-right">
              <button
                class="btn btn-danger px-2"
                :aria-label="`Delete ${rule.name}`"
                @click="remove(rule)"
              >
                &times;
              </button>
            </td>
          </tr>
          <tr v-if="!rules.length">
            <td colspan="7" class="text-ink-2">
              No rules yet. Add one here, or from a ticker's Summary tab, My instruments, the
              Summary page or a saved strategy.
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
