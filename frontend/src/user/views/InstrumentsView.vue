<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink, useRouter } from "vue-router";
import AddAlert from "@/user/components/AddAlert.vue";
import HelpTip from "@/components/HelpTip.vue";
import SignalCounts from "@/user/components/SignalCounts.vue";
import SignedChange from "@/components/SignedChange.vue";
import {
  api,
  errorMessage,
  type InstrumentLine,
  type InstrumentsOverview,
  type Market,
} from "@/user/api/client";
import { formatPct } from "@/lib/calendar";
import {
  STATUS_LABELS,
  type StatusFilter,
  TREND_LABELS,
  filterLines,
  formatMoney,
  formatPrice,
  summaryLink,
} from "@/user/lib/instruments";

const router = useRouter();
const overview = ref<InstrumentsOverview | null>(null);
const error = ref<string | null>(null);
const loading = ref(false);
const status = ref<StatusFilter>("all");
const query = ref("");
const newSymbol = ref("");
const newMarket = ref<Market>("byma");
const newNote = ref("");

const lines = computed(() =>
  filterLines(overview.value?.instruments ?? [], status.value, query.value),
);
const totalCards = computed(() => {
  const found = overview.value;
  if (!found) return [];
  const cards = found.totals.map((total) => ({
    key: total.currency,
    title: total.currency === "USD" ? "In dollars" : "In pesos",
    total,
  }));
  if (found.total_usd && cards.length > 1)
    cards.unshift({ key: "all", title: "Everything, in dollars", total: found.total_usd });
  return cards;
});
const counts = computed(() => {
  const all = overview.value?.instruments ?? [];
  return {
    all: all.length,
    held: all.filter((line) => line.status === "held").length,
    closed: all.filter((line) => line.status === "closed").length,
    watching: all.filter((line) => line.status === "watching").length,
  };
});

async function load() {
  loading.value = true;
  const { data, error: requestError } = await api.GET("/api/instruments");
  loading.value = false;
  error.value = requestError ? errorMessage(requestError) : null;
  overview.value = data ?? null;
}

async function watch() {
  if (!newSymbol.value.trim()) return;
  const { error: requestError } = await api.POST("/api/instruments/watch", {
    body: { symbol: newSymbol.value, market: newMarket.value, note: newNote.value },
  });
  if (requestError) {
    error.value = errorMessage(requestError);
    return;
  }
  newSymbol.value = "";
  newNote.value = "";
  await load();
}

function open(line: InstrumentLine) {
  router.push(summaryLink(line));
}

onMounted(load);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">My instruments</h1>
      <p class="text-sm text-ink-2">
        Your holdings, everything you traded and your watchlist. Click a row for its Summary.
      </p>
      <span v-if="overview?.as_of" class="ml-auto text-sm text-ink-2"
        >Prices as of {{ overview.as_of }}</span
      >
    </div>

    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>

    <div v-if="totalCards.length" class="grid grid-cols-2 gap-3" data-testid="totals">
      <section
        v-for="{ key, title, total } in totalCards"
        :key="key"
        class="card text-sm"
        :class="key === 'all' ? 'col-span-2' : ''"
      >
        <h2 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">
          <HelpTip
            v-if="key === 'all'"
            :label="title"
            definition="Pesos and dollar lines together. Each trade and holding cost is converted at the MEP rate of its own day, and what you hold at the latest MEP, so a result in dollars leaves out the peso's fall."
          />
          <template v-else>{{ title }}</template>
        </h2>
        <dl class="mt-2 grid grid-cols-4 gap-2">
          <div>
            <dt class="text-xs text-ink-2">Held, at cost</dt>
            <dd class="num">{{ formatMoney(total.cost, total.currency) }}</dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">Market value</dt>
            <dd class="num">{{ formatMoney(total.market_value, total.currency) }}</dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">
              <HelpTip
                label="Realized"
                definition="Gains and losses of the sells you entered on the Holdings page: (sell price - average cost) x quantity - fees."
              />
            </dt>
            <dd>
              <SignedChange
                :value="total.realized"
                :text="formatMoney(total.realized, total.currency)"
              />
            </dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">
              <HelpTip
                label="Result"
                definition="Realized gains plus the unrealized result of what you hold: (latest close - average cost) x quantity. Dividends are left out."
              />
            </dt>
            <dd>
              <SignedChange
                :value="total.result"
                :text="formatMoney(total.result, total.currency)"
              />
            </dd>
          </div>
        </dl>
      </section>
    </div>

    <p v-if="overview?.dollar_rate" class="text-sm text-ink-2" data-testid="dollar-rate">
      <template v-if="overview.market_value_usd !== null">
        Everything held, in dollars:
        <span class="num font-semibold text-ink">{{
          formatMoney(overview.market_value_usd, "USD")
        }}</span>
        &middot;
      </template>
      <HelpTip
        label="MEP"
        definition="Pesos per dollar implied by BYMA prices: the median of pesos close / dollar (D line) close over the instruments that traded on both lines. CCL uses the cable (C) lines."
      />
      {{ formatPrice(overview.dollar_rate.mep) }}
      <template v-if="overview.dollar_rate.ccl"
        >&middot; CCL {{ formatPrice(overview.dollar_rate.ccl) }}</template
      >
      on {{ overview.dollar_rate.trade_date }}
    </p>

    <section class="card space-y-3 text-sm">
      <div class="flex flex-wrap items-center gap-2">
        <div class="flex gap-1" role="tablist" aria-label="Filter by status">
          <button
            v-for="key in ['all', 'held', 'closed', 'watching'] as StatusFilter[]"
            :key="key"
            role="tab"
            :aria-selected="status === key"
            :class="['btn px-2 py-0.5 text-xs', status === key ? 'btn-primary' : '']"
            @click="status = key"
          >
            {{ key === "all" ? "All" : STATUS_LABELS[key] }} ({{ counts[key] }})
          </button>
        </div>
        <label class="ml-auto flex items-center gap-2" for="instrument-filter">
          <span class="text-xs text-ink-2">Filter</span>
          <input id="instrument-filter" v-model="query" class="input w-40" placeholder="Ticker" />
        </label>
        <AddAlert origin="instruments" button-label="Alert on all of them" />
      </div>

      <div class="overflow-x-auto">
        <table class="table" data-testid="instruments">
          <thead>
            <tr>
              <th>Instrument</th>
              <th class="text-right">Close, day</th>
              <th>Trend</th>
              <th v-if="overview?.signals_available">
                <HelpTip
                  label="Signals"
                  definition="How many of the decorrelated technical indicators read positive, neutral and negative on the latest bar."
                />
              </th>
              <th class="text-right">Held at cost</th>
              <th class="text-right">Unrealized</th>
              <th class="text-right">Realized</th>
              <th class="text-right">
                <HelpTip
                  label="Result"
                  definition="Realized + unrealized, in the instrument's currency. Below, for pesos lines: the result in dollars, each trade at the MEP rate of its day."
                />
              </th>
              <th>Alerts</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="line in lines"
              :key="line.symbol"
              class="cursor-pointer hover:bg-sunken"
              @click="open(line)"
            >
              <td>
                <RouterLink :to="summaryLink(line)" class="font-semibold text-accent" @click.stop>{{
                  line.symbol
                }}</RouterLink>
                <span class="text-xs text-ink-2">
                  &middot; {{ STATUS_LABELS[line.status] }}
                  <template v-if="line.market === 'us'"> &middot; US</template>
                </span>
                <p v-if="line.name || line.note" class="max-w-56 truncate text-xs text-ink-2">
                  {{ line.name ?? line.note }}
                </p>
              </td>
              <td class="text-right">
                <p class="num">{{ formatPrice(line.close) }}</p>
                <p class="text-xs">
                  <SignedChange :value="line.daily_return" :text="formatPct(line.daily_return)" />
                </p>
                <p
                  v-if="line.close_usd !== null"
                  class="text-xs text-ink-2"
                  data-testid="usd-close"
                >
                  US$ {{ formatPrice(line.close_usd) }}
                  <SignedChange
                    :value="line.daily_return_usd"
                    :text="formatPct(line.daily_return_usd)"
                  />
                </p>
              </td>
              <td>
                <span
                  v-if="line.trend"
                  :class="TREND_LABELS[line.trend].tone"
                  class="whitespace-nowrap"
                >
                  {{ TREND_LABELS[line.trend].icon }} {{ TREND_LABELS[line.trend].text }}
                </span>
                <span v-else class="text-ink-3">-</span>
              </td>
              <td v-if="overview?.signals_available"><SignalCounts :line="line" bar /></td>
              <td class="text-right num whitespace-nowrap">
                <template v-if="line.quantity">
                  {{ line.quantity }}
                  <span class="text-xs text-ink-2">@ {{ formatPrice(line.average_cost) }}</span>
                </template>
                <template v-else>-</template>
              </td>
              <td class="text-right">
                <SignedChange
                  :value="line.unrealized"
                  :text="
                    line.unrealized === null ? '-' : formatMoney(line.unrealized, line.currency)
                  "
                />
                <p v-if="line.unrealized_return !== null" class="text-xs">
                  <SignedChange
                    :value="line.unrealized_return"
                    :text="formatPct(line.unrealized_return)"
                  />
                </p>
              </td>
              <td class="text-right">
                <SignedChange
                  :value="line.realized"
                  :text="line.realized ? formatMoney(line.realized, line.currency) : '-'"
                />
              </td>
              <td class="text-right">
                <SignedChange
                  :value="line.result"
                  :text="line.status === 'watching' ? '-' : formatMoney(line.result, line.currency)"
                />
                <p
                  v-if="line.currency !== 'USD' && line.result_usd !== null"
                  class="text-xs"
                  data-testid="usd-result"
                >
                  <SignedChange
                    :value="line.result_usd"
                    :text="formatMoney(line.result_usd, 'USD')"
                  />
                </p>
              </td>
              <td class="text-xs" @click.stop>
                <div class="flex items-center gap-2">
                  <span class="whitespace-nowrap"
                    >{{ line.alert_rules }} rule{{ line.alert_rules === 1 ? "" : "s" }}</span
                  >
                  <AddAlert
                    :symbol="line.symbol"
                    :market="line.market"
                    :line="line"
                    :price="line.close"
                    origin="instruments"
                    button-label="+"
                    small
                    @added="load"
                  />
                </div>
                <p
                  v-if="line.last_alert"
                  class="max-w-40 truncate text-warn"
                  :title="line.last_alert.message"
                >
                  Fired {{ line.last_alert.market_date }}
                </p>
              </td>
            </tr>
            <tr v-if="!lines.length">
              <td colspan="9" class="text-ink-2">
                <template v-if="loading">Loading&hellip;</template>
                <template v-else-if="overview?.instruments.length"
                  >Nothing matches the filter.</template
                >
                <template v-else>
                  Nothing here yet: add holdings or trades on the
                  <RouterLink to="/holdings" class="link">Holdings</RouterLink> page, or watch an
                  instrument below.
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <form
        class="flex flex-wrap items-end gap-2 border-t border-line-soft pt-3"
        @submit.prevent="watch"
      >
        <label class="flex flex-col gap-1" for="watch-symbol">
          <span class="text-xs text-ink-2">Watch an instrument</span>
          <input id="watch-symbol" v-model="newSymbol" class="input w-32" placeholder="YPFD" />
        </label>
        <label class="flex flex-col gap-1" for="watch-market">
          <span class="text-xs text-ink-2">Market</span>
          <select id="watch-market" v-model="newMarket" class="input">
            <option value="byma">BYMA (pesos)</option>
            <option value="us">US (dollars)</option>
          </select>
        </label>
        <label class="flex flex-col gap-1" for="watch-note">
          <span class="text-xs text-ink-2">Note</span>
          <input
            id="watch-note"
            v-model="newNote"
            class="input w-64"
            placeholder="Why you watch it"
          />
        </label>
        <button type="submit" class="btn btn-primary">Watch</button>
      </form>
    </section>

    <section v-if="overview?.closed_trades.length" class="card space-y-2 text-sm">
      <h2 class="font-semibold">Realized results</h2>
      <table class="table" data-testid="closed">
        <thead>
          <tr>
            <th>Date</th>
            <th>Instrument</th>
            <th class="text-right">Quantity</th>
            <th class="text-right">Cost</th>
            <th class="text-right">Sold at</th>
            <th class="text-right">Held</th>
            <th class="text-right">Gain</th>
            <th class="text-right">Return</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="trade in overview.closed_trades"
            :key="`${trade.symbol}-${trade.trade_date}-${trade.price}`"
          >
            <td class="whitespace-nowrap">{{ trade.trade_date }}</td>
            <td>
              <RouterLink :to="`/indicators/${trade.symbol}?tab=summary`" class="link">{{
                trade.symbol
              }}</RouterLink>
            </td>
            <td class="text-right num">{{ trade.quantity }}</td>
            <td class="text-right num">{{ formatPrice(trade.cost_price) }}</td>
            <td class="text-right num">{{ formatPrice(trade.price) }}</td>
            <td class="text-right num">
              {{ trade.held_days === null ? "-" : `${trade.held_days} d` }}
            </td>
            <td class="text-right">
              <SignedChange :value="trade.gain" :text="formatMoney(trade.gain, trade.currency)" />
              <p v-if="trade.currency !== 'USD' && trade.gain_usd !== null" class="text-xs">
                <SignedChange :value="trade.gain_usd" :text="formatMoney(trade.gain_usd, 'USD')" />
              </p>
            </td>
            <td class="text-right">
              <SignedChange :value="trade.gain_return" :text="formatPct(trade.gain_return)" />
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
