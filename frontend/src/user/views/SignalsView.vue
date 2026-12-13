<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import HelpTip from "@/components/HelpTip.vue";
import SignedChange from "@/components/SignedChange.vue";
import {
  api,
  errorMessage,
  type HorizonCount,
  type SignalBreakdown,
  type SignalCount,
  type SignalVote,
} from "@/user/api/client";
import { formatPct } from "@/lib/calendar";
import { formatValue } from "@/user/lib/indicators";
import {
  METHODS,
  METHOD_TEXT,
  VOTE_STYLES,
  balance,
  describeCounts,
  formatBalance,
  horizonLabel,
  sectionsOf,
  segments,
  voteOf,
  type Method,
} from "@/user/lib/signals";

const VOTES = ["positive", "neutral", "negative"] as const;

const route = useRoute();
const router = useRouter();

const rows = ref<SignalCount[]>([]);
const detail = ref<SignalBreakdown | null>(null);
const error = ref<string | null>(null);
const loading = ref(true);
const expanded = ref(new Set<number>());

const symbol = computed(() => (route.query.symbol ? String(route.query.symbol) : null));
const settlement = computed(() => String(route.query.settlement ?? "24HS"));
const method = computed<Method>(() =>
  route.query.method === "statistical" ? "statistical" : "standard",
);
const search = computed(() => String(route.query.q ?? ""));
const panel = computed(() => String(route.query.panel ?? ""));

const panels = computed(() =>
  [...new Set(rows.value.map((row) => row.panel).filter(Boolean))].sort(),
);
const visible = computed(() => {
  const query = search.value.trim().toUpperCase();
  return rows.value
    .filter((row) => !query || row.symbol.includes(query))
    .filter((row) => !panel.value || row.panel === panel.value);
});
const horizons = computed(() =>
  [...new Set(rows.value.flatMap((row) => row.horizons.map((entry) => entry.horizon)))].sort(
    (left, right) => left - right,
  ),
);
const sections = computed(() => (detail.value ? sectionsOf(detail.value.votes) : []));
const groupCount = computed(() =>
  sections.value.reduce(
    (total, section) =>
      total + section.families.reduce((sum, family) => sum + family.groups.length, 0),
    0,
  ),
);
const indicatorCount = computed(() => detail.value?.votes.length ?? 0);

function go(query: Record<string, string | undefined>) {
  router.replace({ query: { ...route.query, ...query } });
}

function open(row: SignalCount) {
  router.push({ query: { ...route.query, symbol: row.symbol, settlement: row.settlement } });
}

function toggle(group: number) {
  const next = new Set(expanded.value);
  if (next.has(group)) next.delete(group);
  else next.add(group);
  expanded.value = next;
}

function countAt(row: { horizons: HorizonCount[] }, horizon: number): HorizonCount {
  return (
    row.horizons.find((entry) => entry.horizon === horizon) ?? {
      horizon,
      positive: 0,
      neutral: 0,
      negative: 0,
    }
  );
}

function inputs(vote: SignalVote): string {
  return Object.entries(vote.values)
    .map(([column, value]) => `${column} ${formatValue(value ?? null)}`)
    .join(" · ");
}

async function load() {
  loading.value = true;
  error.value = null;
  if (symbol.value) {
    expanded.value = new Set();
    const { data, error: failure } = await api.GET("/api/signals/{symbol}", {
      params: {
        path: { symbol: symbol.value },
        query: { settlement: settlement.value, method: method.value },
      },
    });
    detail.value = data ?? null;
    if (failure) error.value = errorMessage(failure);
  } else {
    detail.value = null;
    const { data, error: failure } = await api.GET("/api/signals", {
      params: { query: { method: method.value } },
    });
    if (failure) error.value = errorMessage(failure);
    else rows.value = data;
  }
  loading.value = false;
}

watch([symbol, settlement, method], load, { immediate: true });
</script>

<template>
  <section class="card space-y-3">
    <div class="flex flex-wrap items-end gap-3">
      <div class="mr-auto">
        <h2 class="text-lg font-semibold">
          <RouterLink
            v-if="symbol"
            :to="{ query: { method: route.query.method } }"
            class="link font-normal"
            >Signals</RouterLink
          >
          <template v-else>Signals</template>
          <template v-if="symbol"> &rsaquo; {{ symbol }}</template>
        </h2>
        <p class="text-sm text-ink-2">
          How many independent indicators read each ticker as positive, neutral or negative.
          <HelpTip
            label="How the count works"
            definition="Each counted indicator stands for a group of indicators of the same horizon, family and reading whose votes move together, so one idea is counted once."
            :interpretation="METHOD_TEXT"
          />
        </p>
      </div>
      <div class="flex items-center gap-1 text-sm" role="group" aria-label="Method">
        <button
          v-for="(info, key) in METHODS"
          :key="key"
          type="button"
          class="btn"
          :class="method === key ? 'border-accent bg-accent-soft font-semibold text-accent' : ''"
          :aria-pressed="method === key"
          :title="info.definition"
          @click="go({ method: key === 'standard' ? undefined : key })"
        >
          {{ info.label }}
        </button>
      </div>
      <template v-if="!symbol">
        <label class="text-sm">
          <span class="sr-only">Search ticker</span>
          <input
            class="input w-36"
            placeholder="Search ticker"
            :value="search"
            @input="go({ q: ($event.target as HTMLInputElement).value || undefined })"
          />
        </label>
        <label class="text-sm">
          <span class="sr-only">Panel</span>
          <select
            class="input w-40"
            :value="panel"
            @change="go({ panel: ($event.target as HTMLSelectElement).value || undefined })"
          >
            <option value="">All panels</option>
            <option v-for="name in panels" :key="name ?? ''" :value="name">{{ name }}</option>
          </select>
        </label>
      </template>
    </div>
    <p class="text-xs text-ink-2">
      <HelpTip
        :label="`${METHODS[method].label} method`"
        :definition="METHODS[method].definition"
      />: {{ METHODS[method].summary }}
    </p>

    <p v-if="error" class="text-sm text-danger">{{ error }}</p>
    <p v-else-if="loading" class="text-sm text-ink-2">Loading&#x2026;</p>

    <template v-else-if="detail">
      <div class="flex flex-wrap items-center gap-6">
        <div>
          <div class="text-xs text-ink-2">Close {{ detail.trade_date }}</div>
          <div class="num text-lg">
            {{ formatValue(detail.close) }}
            <SignedChange :value="detail.daily_return" :text="formatPct(detail.daily_return)" />
          </div>
        </div>
        <div
          v-for="vote in VOTES"
          :key="vote"
          class="rounded-md border border-line px-4 py-2 text-center"
        >
          <div class="num text-2xl font-semibold" :class="VOTE_STYLES[vote].tone">
            <span class="mr-1 text-base" aria-hidden="true">{{ VOTE_STYLES[vote].icon }}</span
            >{{ detail[vote] }}
          </div>
          <div class="text-xs text-ink-2">{{ VOTE_STYLES[vote].text }}</div>
        </div>
        <RouterLink
          :to="{ path: `/indicators/${detail.symbol}`, query: { settlement: detail.settlement } }"
          class="link ml-auto text-sm"
          >All {{ indicatorCount }} indicators and the chart &rarr;</RouterLink
        >
      </div>

      <table class="table">
        <thead>
          <tr>
            <th>Counted indicator</th>
            <th>Vote</th>
            <th class="text-right">Reading</th>
            <th class="text-right">Look-alikes</th>
          </tr>
        </thead>
        <tbody v-for="section in sections" :key="section.horizon">
          <tr>
            <th colspan="4" class="bg-paper text-left">
              <span class="font-semibold text-ink">{{ horizonLabel(section.horizon) }}</span>
              <span
                v-for="vote in VOTES"
                :key="vote"
                class="num ml-3 font-normal"
                :class="VOTE_STYLES[vote].tone"
                ><span aria-hidden="true">{{ VOTE_STYLES[vote].icon }}</span>
                {{ countAt(detail, section.horizon)[vote] }}
                <span class="sr-only">{{ VOTE_STYLES[vote].text }}</span></span
              >
            </th>
          </tr>
          <template v-for="family in section.families" :key="family.family">
            <tr>
              <td colspan="4" class="pt-3 pb-1 text-xs font-semibold tracking-wide text-ink-2">
                {{ family.label }}
              </td>
            </tr>
            <template v-for="entry in family.groups" :key="entry.group">
              <tr>
                <td class="pl-6">
                  <HelpTip
                    :label="entry.representative.label"
                    :meta="`Counted for group ${entry.group}: ${family.label.toLowerCase()}, ${entry.representative.reading} reading, ${entry.representative.bars} bars`"
                    :definition="entry.representative.rule"
                    :interpretation="`Stands for ${entry.members.length} look-alike(s). It votes on ${formatPct(entry.representative.coverage, 0)} of bars.`"
                  />
                </td>
                <td :class="VOTE_STYLES[voteOf(entry.representative.vote)].tone">
                  <span aria-hidden="true">{{
                    VOTE_STYLES[voteOf(entry.representative.vote)].icon
                  }}</span>
                  {{ VOTE_STYLES[voteOf(entry.representative.vote)].text }}
                </td>
                <td class="num text-right text-sm text-ink-2">
                  {{ inputs(entry.representative) }}
                </td>
                <td class="text-right">
                  <button
                    v-if="entry.members.length"
                    type="button"
                    class="link text-sm"
                    :aria-expanded="expanded.has(entry.group)"
                    @click="toggle(entry.group)"
                  >
                    {{ entry.agreeing }} of {{ entry.members.length }} agree
                    <template v-if="expanded.has(entry.group)">&uarr;</template>
                    <template v-else>&darr;</template>
                  </button>
                  <span v-else class="text-sm text-ink-3">none</span>
                </td>
              </tr>
              <template v-if="expanded.has(entry.group)">
                <tr v-for="member in entry.members" :key="member.indicator" class="bg-sunken">
                  <td class="pl-12 text-sm">
                    <HelpTip
                      :label="member.label"
                      :meta="`Look-alike in group ${entry.group}, not counted`"
                      :definition="member.rule"
                      :interpretation="`Its votes correlate ${formatValue(member.correlation ?? null)} on average with the rest of the group. It votes on ${formatPct(member.coverage, 0)} of bars.`"
                    />
                  </td>
                  <td class="text-sm" :class="VOTE_STYLES[voteOf(member.vote)].tone">
                    <span aria-hidden="true">{{ VOTE_STYLES[voteOf(member.vote)].icon }}</span>
                    {{ VOTE_STYLES[voteOf(member.vote)].text }}
                  </td>
                  <td class="num text-right text-sm text-ink-2">{{ inputs(member) }}</td>
                  <td></td>
                </tr>
              </template>
            </template>
          </template>
        </tbody>
      </table>
      <p class="text-xs text-ink-2">
        {{ groupCount }} counted indicators stand for all {{ indicatorCount }} voting indicators.
        Open a group's look-alikes to see the votes that were not counted.
      </p>
    </template>

    <template v-else>
      <p v-if="!visible.length" class="text-sm text-ink-2">No tickers match.</p>
      <table v-else class="table whitespace-nowrap">
        <thead>
          <tr>
            <th>Ticker</th>
            <th class="text-right">Close</th>
            <th class="text-right">1d</th>
            <th v-for="horizon in horizons" :key="horizon" class="text-right">
              <span :title="horizonLabel(horizon)">{{ horizon }} bars</span>
            </th>
            <th class="text-right">Total</th>
            <th class="w-56">Balance</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in visible"
            :key="`${row.symbol}|${row.settlement}`"
            class="cursor-pointer hover:bg-sunken"
            @click="open(row)"
          >
            <td>
              <RouterLink
                :to="{
                  query: { ...route.query, symbol: row.symbol, settlement: row.settlement },
                }"
                class="font-semibold text-accent hover:underline"
                @click.stop
                >{{ row.symbol }}</RouterLink
              >
              <span class="ml-1 text-xs text-ink-2">{{ row.currency ?? "" }}</span>
            </td>
            <td class="text-right num">{{ formatValue(row.close) }}</td>
            <td class="text-right">
              <SignedChange :value="row.daily_return" :text="formatPct(row.daily_return)" />
            </td>
            <td
              v-for="horizon in horizons"
              :key="horizon"
              class="text-right num text-sm"
              :aria-label="`${horizon} bars: ${describeCounts(countAt(row, horizon))}`"
            >
              <span v-for="vote in VOTES" :key="vote" class="ml-1.5" :class="VOTE_STYLES[vote].tone"
                ><span class="text-[0.8em]" aria-hidden="true">{{ VOTE_STYLES[vote].icon }}</span
                >{{ countAt(row, horizon)[vote] }}</span
              >
            </td>
            <td class="text-right num" :aria-label="describeCounts(row)">
              <span
                v-for="vote in VOTES"
                :key="vote"
                class="ml-1.5 font-semibold"
                :class="VOTE_STYLES[vote].tone"
                ><span class="text-[0.8em]" aria-hidden="true">{{ VOTE_STYLES[vote].icon }}</span
                >{{ row[vote] }}</span
              >
            </td>
            <td>
              <div class="flex items-center gap-2">
                <div
                  class="flex h-2.5 flex-1 overflow-hidden rounded-sm bg-sunken"
                  role="img"
                  :aria-label="describeCounts(row)"
                  :title="describeCounts(row)"
                >
                  <div class="bg-gain-mark" :style="{ width: `${segments(row).positive}%` }" />
                  <div class="bg-line" :style="{ width: `${segments(row).neutral}%` }" />
                  <div class="bg-loss-mark" :style="{ width: `${segments(row).negative}%` }" />
                </div>
                <SignedChange
                  class="w-8 text-right"
                  :value="balance(row)"
                  :text="formatBalance(balance(row))"
                />
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="text-xs text-ink-2">
        Latest traded bar per ticker ({{ visible.length }} of {{ rows.length }}), most positive on
        balance first. Counts are &#x25b2; positive, &#x25cf; neutral, &#x25bc; negative, per
        horizon and in total; indicators still warming up are left out. Click a ticker to see what
        is behind them.
      </p>
    </template>
  </section>
</template>
