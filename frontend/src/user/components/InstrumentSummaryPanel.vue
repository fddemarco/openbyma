<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";
import AddAlert from "@/user/components/AddAlert.vue";
import HelpTip from "@/components/HelpTip.vue";
import ResultChart from "@/user/components/ResultChart.vue";
import SignalCounts from "@/user/components/SignalCounts.vue";
import SignedChange from "@/components/SignedChange.vue";
import { formatRuleValue, loadAlertOptions, ruleBody } from "@/user/lib/alerts";
import {
  api,
  errorMessage,
  type AlertOptions,
  type InstrumentSummary,
  type Market,
  type TargetSet,
} from "@/user/api/client";
import { formatPct } from "@/lib/calendar";
import {
  STATUS_LABELS,
  TREND_LABELS,
  formatMoney,
  formatPrice,
  signalSplit,
} from "@/user/lib/instruments";

/** The Summary tab of a ticker: readings, position, results over time, trades and alerts. */
const props = defineProps<{ symbol: string; market?: Market; targets?: TargetSet | null }>();

const summary = ref<InstrumentSummary | null>(null);
const options = ref<AlertOptions | null>(null);
const error = ref<string | null>(null);
const notice = ref<string | null>(null);

const line = computed(() => summary.value?.line ?? null);
const infos = computed(
  () => new Map(options.value?.conditions.map((info) => [info.condition, info])),
);
const nearTarget = computed(() => props.targets?.targets[0] ?? null);
const strong = computed(
  () =>
    line.value?.above_long_average &&
    line.value.long_average_rising &&
    line.value.from_high !== null &&
    line.value.from_high >= -0.25,
);
const split = computed(() => (line.value ? signalSplit(line.value) : null));
const inDollars = ref(false);
const chartPoints = computed(() =>
  inDollars.value && summary.value?.history_usd.length
    ? summary.value.history_usd
    : (summary.value?.history ?? []),
);
const chartCurrency = computed(() =>
  inDollars.value && summary.value?.history_usd.length ? "USD" : (line.value?.currency ?? ""),
);

async function load() {
  const [response, loaded] = await Promise.all([
    api.GET("/api/instruments/{symbol}", {
      params: { path: { symbol: props.symbol }, query: { market: props.market } },
    }),
    loadAlertOptions(),
  ]);
  options.value = loaded;
  error.value = response.error ? errorMessage(response.error) : null;
  summary.value = response.data ?? null;
}

async function toggleWatch() {
  const current = summary.value;
  if (!current) return;
  if (current.watched_id !== null) {
    await api.DELETE("/api/instruments/watch/{watched_id}", {
      params: { path: { watched_id: current.watched_id } },
    });
  } else {
    await api.POST("/api/instruments/watch", {
      body: { symbol: props.symbol, market: current.line.market, note: "" },
    });
  }
  await load();
}

async function alertAt(condition: "price_above" | "price_below", price: number) {
  const target = { symbol: props.symbol, market: line.value?.market, origin: "targets" };
  const { error: requestError } = await api.POST("/api/alerts/rules", {
    body: ruleBody(target, condition, +price.toFixed(2)),
  });
  notice.value = requestError
    ? errorMessage(requestError)
    : `Added: ${condition === "price_above" ? "at or above" : "at or below"} ${formatPrice(price)}.`;
  await load();
}

onMounted(load);
watch(() => [props.symbol, props.market], load);
</script>

<template>
  <div class="space-y-4">
    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>
    <template v-if="summary && line">
      <div class="grid gap-3 md:grid-cols-4" data-testid="summary-tiles">
        <section class="card text-sm">
          <h3 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">Last close</h3>
          <p class="mt-1 num text-lg">{{ formatPrice(line.close) }}</p>
          <p class="text-xs text-ink-2">
            {{ line.currency }} &middot; {{ line.trade_date ?? "no prices loaded" }}
            <SignedChange
              v-if="line.daily_return !== null"
              :value="line.daily_return"
              :text="formatPct(line.daily_return)"
            />
          </p>
        </section>
        <section class="card text-sm">
          <h3 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">
            <HelpTip
              label="Trend"
              definition="The weekly summary's rule: up when the close is above its 50-day average and the 50-day is above the 200-day; down for the reverse; mixed otherwise. Needs 200 days of prices."
            />
          </h3>
          <p v-if="line.trend" class="mt-1 text-lg" :class="TREND_LABELS[line.trend].tone">
            {{ TREND_LABELS[line.trend].icon }} {{ TREND_LABELS[line.trend].text }}
          </p>
          <p v-else class="mt-1 text-ink-2">Not enough history</p>
          <p class="text-xs text-ink-2">
            <template v-if="line.from_high !== null"
              >{{ formatPct(line.from_high) }} from the 250-day high</template
            >
            <template v-if="strong"> &middot; in the strong trends list</template>
          </p>
        </section>
        <section class="card text-sm">
          <h3 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">
            <HelpTip
              label="Indicator signals"
              definition="How many of the decorrelated technical indicators read positive, neutral or negative on the latest bar. Indicators still warming up are not counted."
            />
          </h3>
          <template v-if="split">
            <p class="mt-1 text-lg"><SignalCounts :line="line" bar /></p>
            <p class="text-xs text-ink-2">{{ split.total }} indicators counted</p>
          </template>
          <p v-else class="mt-1 text-ink-2">
            {{
              summary.signals_available
                ? "No signals for this ticker"
                : "Not built yet (indicators pipeline)"
            }}
          </p>
        </section>
        <section class="card text-sm">
          <h3 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">On my list</h3>
          <p class="mt-1 text-lg">
            {{ summary.tracked ? STATUS_LABELS[line.status] : "Not tracked" }}
          </p>
          <button
            v-if="line.status === 'watching' || !summary.tracked"
            class="btn mt-1 px-2 py-0.5 text-xs"
            @click="toggleWatch"
          >
            {{ summary.watched_id !== null ? "Stop watching" : "Watch" }}
          </button>
          <RouterLink v-else to="/instruments" class="link text-xs"
            >My instruments &rarr;</RouterLink
          >
        </section>
      </div>

      <section class="card text-sm" data-testid="returns">
        <h3 class="mb-2 font-semibold">Returns</h3>
        <dl class="flex flex-wrap gap-6">
          <div v-for="item in summary.returns" :key="item.days">
            <dt class="text-xs text-ink-2">{{ item.days }} days</dt>
            <dd><SignedChange :value="item.value" :text="formatPct(item.value)" /></dd>
          </div>
          <p v-if="!summary.returns.length" class="text-ink-2">No prices loaded.</p>
        </dl>
        <template v-if="summary.returns_usd.length">
          <h4 class="mt-3 mb-2 text-xs font-semibold tracking-wide text-ink-2 uppercase">
            <HelpTip
              label="In dollars (MEP)"
              definition="Each pesos close divided by the MEP dollar rate of its day. The rate is the median of pesos close / dollar (D line) close over every instrument that traded on both lines that day."
            />
          </h4>
          <dl class="flex flex-wrap gap-6" data-testid="returns-usd">
            <div v-for="item in summary.returns_usd" :key="item.days">
              <dt class="text-xs text-ink-2">{{ item.days }} days</dt>
              <dd><SignedChange :value="item.value" :text="formatPct(item.value)" /></dd>
            </div>
          </dl>
        </template>
      </section>

      <section class="card space-y-3 text-sm" data-testid="position">
        <h3 class="font-semibold">My results</h3>
        <dl class="grid grid-cols-6 gap-3">
          <div>
            <dt class="text-xs text-ink-2">Quantity</dt>
            <dd class="num">{{ line.quantity || "-" }}</dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">Average cost</dt>
            <dd class="num">{{ formatPrice(line.average_cost) }}</dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">Market value</dt>
            <dd class="num">{{ formatMoney(line.market_value, line.currency) }}</dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">Unrealized</dt>
            <dd>
              <SignedChange
                :value="line.unrealized"
                :text="formatMoney(line.unrealized, line.currency)"
              />
              <span v-if="line.unrealized_return !== null" class="ml-1 text-xs">
                <SignedChange
                  :value="line.unrealized_return"
                  :text="formatPct(line.unrealized_return)"
                />
              </span>
            </dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">Realized</dt>
            <dd>
              <SignedChange
                :value="line.realized"
                :text="formatMoney(line.realized, line.currency)"
              />
            </dd>
          </div>
          <div>
            <dt class="text-xs text-ink-2">Result</dt>
            <dd>
              <SignedChange :value="line.result" :text="formatMoney(line.result, line.currency)" />
            </dd>
          </div>
        </dl>
        <p
          v-if="line.currency !== 'USD' && line.result_usd !== null"
          class="text-sm"
          data-testid="result-usd"
        >
          <HelpTip
            label="In dollars"
            definition="Each trade (or the holding's cost) at the MEP rate of its day, what you hold at the latest MEP. Unlike the pesos result, it leaves out the peso's fall."
          />: result
          <SignedChange :value="line.result_usd" :text="formatMoney(line.result_usd, 'USD')" />
          <template v-if="line.average_cost_usd !== null">
            &middot; average cost US$ {{ formatPrice(line.average_cost_usd) }}
          </template>
          <template v-if="line.realized_usd"
            >&middot; realized {{ formatMoney(line.realized_usd, "USD") }}</template
          >
        </p>
        <p v-if="line.held_since || line.target_price || summary.thesis" class="text-xs text-ink-2">
          <template v-if="line.held_since">Held since {{ line.held_since }}. </template>
          <template v-if="line.target_price"
            >Your target {{ formatPrice(line.target_price) }}.
          </template>
          <template v-if="summary.thesis">Thesis: {{ summary.thesis }}</template>
        </p>
        <div
          v-if="summary.history.length && summary.history_usd.length"
          class="flex gap-1"
          role="tablist"
          aria-label="Result currency"
        >
          <button
            v-for="dollars in [false, true]"
            :key="String(dollars)"
            role="tab"
            :aria-selected="inDollars === dollars"
            :class="['btn px-2 py-0.5 text-xs', inDollars === dollars ? 'btn-primary' : '']"
            @click="inDollars = dollars"
          >
            {{ dollars ? "In dollars (MEP)" : `In ${line.currency}` }}
          </button>
        </div>
        <ResultChart
          v-if="summary.history.length"
          :points="chartPoints"
          :currency="chartCurrency"
        />
        <p v-else class="text-ink-2">
          No result history: enter trades (or a holding with its cost and purchase date) on the
          <RouterLink to="/holdings" class="link">Holdings</RouterLink> page.
        </p>
        <table v-if="summary.trades.length" class="table" data-testid="trades">
          <thead>
            <tr>
              <th>Date</th>
              <th>Side</th>
              <th class="text-right">Quantity</th>
              <th class="text-right">Price</th>
              <th class="text-right">Fees</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="trade in summary.trades" :key="trade.id">
              <td class="whitespace-nowrap">{{ trade.trade_date }}</td>
              <td>{{ trade.side === "buy" ? "Buy" : "Sell" }}</td>
              <td class="text-right num">{{ trade.quantity }}</td>
              <td class="text-right num">{{ formatPrice(trade.price) }}</td>
              <td class="text-right num">{{ formatPrice(trade.fees) }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="card space-y-3 text-sm" data-testid="alerts">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="mr-auto font-semibold">Alerts</h3>
          <template v-if="nearTarget">
            <button class="btn px-2 py-0.5 text-xs" @click="alertAt('price_below', nearTarget.buy)">
              Alert at the buy target {{ formatPrice(nearTarget.buy) }}
            </button>
            <button
              class="btn px-2 py-0.5 text-xs"
              @click="alertAt('price_above', nearTarget.sell)"
            >
              Alert at the sell target {{ formatPrice(nearTarget.sell) }}
            </button>
          </template>
          <AddAlert
            :symbol="symbol"
            :market="line.market"
            :line="line"
            :price="line.close"
            origin="ticker"
            @added="load"
          />
        </div>
        <p v-if="notice" class="text-xs text-ink-2" role="status">{{ notice }}</p>
        <ul v-if="summary.rules.length" class="divide-y divide-line-soft">
          <li v-for="rule in summary.rules" :key="rule.id" class="flex items-baseline gap-2 py-1">
            <span :class="rule.enabled ? '' : 'text-ink-3'">
              {{ infos.get(rule.condition)?.label ?? rule.condition }}
              <span class="num">{{ formatRuleValue(infos.get(rule.condition), rule.value) }}</span>
            </span>
            <span class="text-xs text-ink-2">{{
              rule.symbol ? "this instrument" : "all my instruments"
            }}</span>
            <span v-if="rule.holding.includes(symbol)" class="text-xs font-medium text-warn"
              >holds now</span
            >
          </li>
        </ul>
        <p v-else class="text-ink-2">No alert covers this instrument yet.</p>
        <div v-if="summary.events.length">
          <h4 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">Fired</h4>
          <ul>
            <li v-for="event in summary.events" :key="event.id" class="py-0.5">
              <span class="num text-xs text-ink-2">{{ event.market_date }}</span>
              {{ event.message }}
            </li>
          </ul>
        </div>
      </section>
    </template>
  </div>
</template>
