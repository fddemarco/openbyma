<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import HelpTip from "@/components/HelpTip.vue";
import {
  api,
  errorMessage,
  type Holding,
  type HoldingCreate,
  type Policy,
  type PortfolioReview,
  type Trade,
  type TradeCreate,
} from "@/user/api/client";
import {
  KINDS,
  blankHolding,
  blankTrade,
  formatPoints,
  formatShare,
  formatUsd,
  optionalNumber,
  targetsTotal,
} from "@/user/lib/holdings";
import { formatPercent } from "@/user/lib/strategies";
import SignedChange from "@/components/SignedChange.vue";
import { parseHorizons, parseSymbols } from "@/user/lib/summary";

type Tab = "holdings" | "trades" | "policy";

const holdings = ref<Holding[]>([]);
const trades = ref<Trade[]>([]);
const policy = ref<Policy | null>(null);
const review = ref<PortfolioReview | null>(null);
const tab = ref<Tab>("holdings");
const form = ref<HoldingCreate>(blankHolding());
const editingId = ref<number | null>(null);
const trade = ref<TradeCreate>(blankTrade(new Date().toISOString().slice(0, 10)));
const error = ref<string | null>(null);
const notice = ref<string | null>(null);

const lines = computed(() => new Map(review.value?.positions.map((line) => [line.symbol, line])));
const sleeveLabels = computed(
  () => new Map(policy.value?.sleeves.map((sleeve) => [sleeve.key, sleeve.label])),
);
const total = computed(() => (policy.value ? targetsTotal(policy.value) : 1));

async function load() {
  const [holdingList, tradeList, saved] = await Promise.all([
    api.GET("/api/holdings"),
    api.GET("/api/holdings/trades"),
    api.GET("/api/holdings/policy"),
  ]);
  if (holdingList.data) holdings.value = holdingList.data;
  if (tradeList.data) trades.value = tradeList.data;
  if (saved.data) {
    policy.value = saved.data;
    if (!form.value.sleeve) form.value.sleeve = saved.data.sleeves[0]?.key ?? "";
  }
  await refreshReview();
}

async function refreshReview() {
  const res = await api.GET("/api/holdings/review");
  if (res.data) review.value = res.data;
  else error.value = errorMessage(res.error);
}

async function saveHolding() {
  const body = { ...form.value };
  const res =
    editingId.value === null
      ? await api.POST("/api/holdings", { body })
      : await api.PUT("/api/holdings/{holding_id}", {
          params: { path: { holding_id: editingId.value } },
          body,
        });
  if (res.error) {
    error.value = errorMessage(res.error);
    return;
  }
  error.value = null;
  editingId.value = null;
  form.value = blankHolding(form.value.sleeve);
  await load();
}

function editHolding(holding: Holding) {
  editingId.value = holding.id;
  const { id: _id, updated_at: _updated, ...fields } = holding;
  form.value = fields;
}

async function removeHolding(holding: Holding) {
  await api.DELETE("/api/holdings/{holding_id}", {
    params: { path: { holding_id: holding.id } },
  });
  await load();
}

async function saveTrade() {
  const res = await api.POST("/api/holdings/trades", { body: trade.value });
  if (res.error) {
    error.value = errorMessage(res.error);
    return;
  }
  error.value = null;
  trade.value = blankTrade(trade.value.trade_date);
  await load();
}

async function removeTrade(item: Trade) {
  await api.DELETE("/api/holdings/trades/{trade_id}", {
    params: { path: { trade_id: item.id } },
  });
  await load();
}

async function savePolicy() {
  if (!policy.value) return;
  const res = await api.PUT("/api/holdings/policy", { body: policy.value });
  if (res.data) {
    policy.value = res.data;
    error.value = null;
    notice.value = "Policy saved.";
    await refreshReview();
  } else error.value = errorMessage(res.error);
}

function addSleeve() {
  policy.value?.sleeves.push({
    key: `sleeve-${policy.value.sleeves.length + 1}`,
    label: "",
    target: 0,
  });
}

onMounted(load);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">Holdings</h1>
      <span class="text-sm text-ink-2">
        Your positions, trades and investment policy. The weekly email checks them against the
        <RouterLink to="/rules" class="text-accent hover:underline">portfolio rules</RouterLink>.
      </span>
    </div>
    <p v-if="error" class="card text-sm text-danger" role="alert">{{ error }}</p>

    <section v-if="review" class="card space-y-3 text-sm" aria-label="Review">
      <ul v-if="review.notes.length" class="list-disc pl-5 text-warn">
        <li v-for="note in review.notes" :key="note">{{ note }}</li>
      </ul>
      <template v-if="review.allocation">
        <p>
          Portfolio <b>{{ formatUsd(review.allocation.total_usd) }}</b>
          <template v-if="review.allocation.ccl">
            at CCL {{ review.allocation.ccl.toFixed(0) }}</template
          >.
          <template v-if="review.allocation.usd_return !== null">
            Since purchase, in dollars:
            <b
              ><SignedChange
                :value="review.allocation.usd_return"
                :text="formatPercent(review.allocation.usd_return)"
            /></b>
            <template v-if="review.allocation.benchmark_return !== null">
              vs {{ review.allocation.benchmark }}
              {{ formatPercent(review.allocation.benchmark_return) }}</template
            >.
          </template>
          Dollar assets {{ formatShare(review.allocation.usd_share)
          }}<template v-if="review.allocation.usd_target !== null">
            (target {{ formatShare(review.allocation.usd_target) }})</template
          >.
        </p>
        <table class="table" data-testid="sleeves">
          <thead>
            <tr>
              <th>Sleeve</th>
              <th class="text-right">Value</th>
              <th class="text-right">Weight</th>
              <th class="text-right">Target</th>
              <th class="text-right">
                <HelpTip
                  label="Drift"
                  definition="Weight minus target, in percentage points. Past the band, the sleeve is due for rebalancing in the review week."
                />
              </th>
              <th class="text-right">Trade</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="sleeve in review.allocation.sleeves" :key="sleeve.key">
              <td>{{ sleeve.label }}</td>
              <td class="text-right num">{{ formatUsd(sleeve.value_usd) }}</td>
              <td class="text-right num">{{ formatShare(sleeve.weight) }}</td>
              <td class="text-right num">{{ formatShare(sleeve.target) }}</td>
              <td
                class="text-right num"
                :class="sleeve.outside_band ? 'font-semibold text-danger' : ''"
              >
                {{ formatPoints(sleeve.drift) }}
                <span v-if="sleeve.outside_band" class="sr-only">outside the band</span>
              </td>
              <td class="text-right num">
                {{ sleeve.trade_usd === null ? "-" : formatUsd(sleeve.trade_usd) }}
              </td>
            </tr>
          </tbody>
        </table>
        <p class="text-ink-2">
          <template v-if="review.allocation.review_due">
            <b>Review week:</b> rebalance the sleeves outside the band, new cash first.
          </template>
          <template v-else>
            Next review {{ review.allocation.next_review ?? "not scheduled" }}.
            <template v-if="review.allocation.underweight">
              New cash and dividends go to <b>{{ review.allocation.underweight }}</b
              >.
            </template>
          </template>
        </p>
        <p
          v-for="breach in review.allocation.breaches"
          :key="breach.scope + breach.name"
          class="text-danger"
        >
          {{ breach.scope === "position" ? "Position" : "Sector" }} <b>{{ breach.name }}</b> is
          {{ formatShare(breach.weight) }}, above the {{ formatShare(breach.cap) }} cap.
        </p>
      </template>
    </section>

    <div class="flex gap-1" role="tablist">
      <button
        v-for="(label, key) in {
          holdings: 'Holdings',
          trades: 'Trades',
          policy: 'Target mix and policy',
        }"
        :key="key"
        role="tab"
        :aria-selected="tab === key"
        :class="['btn', tab === key ? 'btn-primary' : '']"
        @click="tab = key"
      >
        {{ label }}
      </button>
    </div>

    <section v-if="tab === 'holdings'" class="card space-y-3 text-sm">
      <table class="table" data-testid="holdings">
        <thead>
          <tr>
            <th>Holding</th>
            <th>Sleeve</th>
            <th class="text-right">Quantity</th>
            <th class="text-right">Value</th>
            <th class="text-right">Weight</th>
            <th class="text-right">
              <HelpTip
                label="Pesos"
                definition="Return since purchase in pesos = (1 + USD return) x (1 + CCL effect) - 1."
              />
            </th>
            <th class="text-right">USD</th>
            <th class="text-right">CCL</th>
            <th class="text-right">
              <HelpTip
                label="vs bench."
                definition="USD return minus the benchmark's over the same dates."
              />
            </th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="holding in holdings" :key="holding.id">
            <td>
              <b>{{ holding.symbol }}</b>
              <span class="text-xs text-ink-2"> &middot; {{ KINDS[holding.kind] }}</span>
              <p v-if="lines.get(holding.symbol)?.target_hit" class="text-xs font-medium text-warn">
                Target reached: review the thesis
              </p>
            </td>
            <td>{{ sleeveLabels.get(holding.sleeve) ?? holding.sleeve }}</td>
            <td class="text-right num">{{ holding.quantity }}</td>
            <td class="text-right num">
              {{ formatUsd(lines.get(holding.symbol)?.value_usd) }}
            </td>
            <td class="text-right num">
              {{ formatShare(lines.get(holding.symbol)?.weight) }}
            </td>
            <td class="text-right">
              <SignedChange
                :value="lines.get(holding.symbol)?.peso_return"
                :text="formatPercent(lines.get(holding.symbol)?.peso_return)"
              />
            </td>
            <td class="text-right">
              <SignedChange
                :value="lines.get(holding.symbol)?.usd_return"
                :text="formatPercent(lines.get(holding.symbol)?.usd_return)"
              />
            </td>
            <td class="text-right num">
              {{ formatPercent(lines.get(holding.symbol)?.ccl_effect) }}
            </td>
            <td class="text-right">
              <SignedChange
                :value="lines.get(holding.symbol)?.excess_return"
                :text="formatPercent(lines.get(holding.symbol)?.excess_return)"
              />
            </td>
            <td class="whitespace-nowrap text-right">
              <button
                class="btn px-2"
                :aria-label="`Edit ${holding.symbol}`"
                @click="editHolding(holding)"
              >
                Edit
              </button>
              <button
                class="btn btn-danger px-2"
                :aria-label="`Remove ${holding.symbol}`"
                @click="removeHolding(holding)"
              >
                &times;
              </button>
            </td>
          </tr>
          <tr v-if="!holdings.length">
            <td colspan="10" class="text-ink-2">No holdings yet: add the first one below.</td>
          </tr>
        </tbody>
      </table>

      <form
        class="grid grid-cols-6 gap-2 rounded border border-line p-3"
        @submit.prevent="saveHolding"
      >
        <h2 class="col-span-6 font-semibold">
          {{ editingId === null ? "Add a holding" : `Edit ${form.symbol}` }}
        </h2>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Ticker</span>
          <input v-model="form.symbol" class="input" required aria-label="Ticker" />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Kind</span>
          <select v-model="form.kind" class="input" aria-label="Kind">
            <option v-for="(label, value) in KINDS" :key="value" :value="value">{{ label }}</option>
          </select>
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Sleeve</span>
          <select v-model="form.sleeve" class="input" aria-label="Sleeve">
            <option v-for="sleeve in policy?.sleeves ?? []" :key="sleeve.key" :value="sleeve.key">
              {{ sleeve.label }}
            </option>
          </select>
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Quantity</span>
          <input
            v-model.number="form.quantity"
            type="number"
            step="any"
            min="0"
            class="input"
            aria-label="Quantity"
          />
        </label>
        <label v-if="form.kind === 'cash' || form.kind === 'other'" class="flex flex-col gap-1">
          <span class="text-ink-2">Currency</span>
          <select v-model="form.currency" class="input" aria-label="Currency">
            <option value="ARS">ARS</option>
            <option value="USD">USD</option>
          </select>
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Price paid</span>
          <input
            type="number"
            step="any"
            class="input"
            aria-label="Price paid"
            :value="form.cost_price ?? ''"
            @change="form.cost_price = optionalNumber(($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Bought on</span>
          <input
            type="date"
            class="input"
            aria-label="Bought on"
            :value="form.bought_on ?? ''"
            @change="form.bought_on = ($event.target as HTMLInputElement).value || null"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Manual price</span>
          <input
            type="number"
            step="any"
            class="input"
            aria-label="Manual price"
            :value="form.manual_price ?? ''"
            @change="form.manual_price = optionalNumber(($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Your target price</span>
          <input
            type="number"
            step="any"
            class="input"
            aria-label="Target price"
            :value="form.target_price ?? ''"
            @change="form.target_price = optionalNumber(($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Sector (optional)</span>
          <input
            class="input"
            aria-label="Sector"
            :value="form.sector ?? ''"
            @change="form.sector = ($event.target as HTMLInputElement).value || null"
          />
        </label>
        <label class="col-span-2 flex flex-col gap-1">
          <span class="text-ink-2">Thesis: why you hold it</span>
          <input v-model="form.thesis" class="input" aria-label="Thesis" />
        </label>
        <div class="col-span-6 flex gap-2">
          <button type="submit" class="btn btn-primary">
            {{ editingId === null ? "Add holding" : "Save holding" }}
          </button>
          <button
            v-if="editingId !== null"
            type="button"
            class="btn"
            @click="
              editingId = null;
              form = blankHolding(form.sleeve);
            "
          >
            Cancel
          </button>
        </div>
      </form>
    </section>

    <section v-else-if="tab === 'trades'" class="card space-y-3 text-sm">
      <p class="text-xs text-ink-2">
        Trades feed the turnover meter and the realized gains and losses; holdings are not changed
        by them.
      </p>
      <table class="table" data-testid="trades">
        <thead>
          <tr>
            <th>Date</th>
            <th>Ticker</th>
            <th>Side</th>
            <th class="text-right">Quantity</th>
            <th class="text-right">Price</th>
            <th class="text-right">Fees</th>
            <th class="text-right">Price paid</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in trades" :key="item.id">
            <td>{{ item.trade_date }}</td>
            <td>{{ item.symbol }}</td>
            <td>{{ item.side }}</td>
            <td class="text-right num">{{ item.quantity }}</td>
            <td class="text-right num">{{ item.price }} {{ item.currency }}</td>
            <td class="text-right num">{{ item.fees }}</td>
            <td class="text-right num">{{ item.cost_price ?? "-" }}</td>
            <td class="text-right">
              <button
                class="btn btn-danger px-2"
                :aria-label="`Remove trade ${item.id}`"
                @click="removeTrade(item)"
              >
                &times;
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <form class="grid grid-cols-8 items-end gap-2" @submit.prevent="saveTrade">
        <input v-model="trade.trade_date" type="date" class="input" aria-label="Trade date" />
        <input
          v-model="trade.symbol"
          class="input"
          placeholder="Ticker"
          aria-label="Trade ticker"
          required
        />
        <select v-model="trade.side" class="input" aria-label="Side">
          <option value="buy">Buy</option>
          <option value="sell">Sell</option>
        </select>
        <input
          v-model.number="trade.quantity"
          type="number"
          step="any"
          class="input"
          placeholder="Quantity"
          aria-label="Trade quantity"
        />
        <input
          v-model.number="trade.price"
          type="number"
          step="any"
          class="input"
          placeholder="Price"
          aria-label="Trade price"
        />
        <select v-model="trade.currency" class="input" aria-label="Trade currency">
          <option value="ARS">ARS</option>
          <option value="USD">USD</option>
        </select>
        <input
          v-model.number="trade.fees"
          type="number"
          step="any"
          class="input"
          placeholder="Fees"
          aria-label="Fees"
        />
        <input
          type="number"
          step="any"
          class="input"
          placeholder="Price paid (sells)"
          aria-label="Trade price paid"
          :value="trade.cost_price ?? ''"
          @change="trade.cost_price = optionalNumber(($event.target as HTMLInputElement).value)"
        />
        <button type="submit" class="btn btn-primary col-span-2">Add trade</button>
      </form>
    </section>

    <section v-else-if="policy" class="card space-y-3 text-sm">
      <h2 class="font-semibold">Target mix</h2>
      <table class="table" data-testid="policy-sleeves">
        <thead>
          <tr>
            <th>Key</th>
            <th>Label</th>
            <th class="text-right">Target (%)</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(sleeve, index) in policy.sleeves" :key="index">
            <td>
              <input
                v-model="sleeve.key"
                class="input"
                :aria-label="`Key of sleeve ${index + 1}`"
              />
            </td>
            <td>
              <input
                v-model="sleeve.label"
                class="input"
                :aria-label="`Label of sleeve ${index + 1}`"
              />
            </td>
            <td>
              <input
                type="number"
                step="1"
                min="0"
                max="100"
                class="input text-right"
                :aria-label="`Target of sleeve ${index + 1}`"
                :value="+(sleeve.target * 100).toFixed(2)"
                @change="sleeve.target = Number(($event.target as HTMLInputElement).value) / 100"
              />
            </td>
            <td>
              <button
                class="btn btn-danger px-2"
                :aria-label="`Remove sleeve ${index + 1}`"
                @click="policy.sleeves.splice(index, 1)"
              >
                &times;
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <p
        :class="Math.abs(total - 1) > 0.001 ? 'text-danger' : 'text-ink-2'"
        data-testid="targets-total"
      >
        Targets add up to {{ formatShare(total)
        }}{{ Math.abs(total - 1) > 0.001 ? ": they must add up to 100%." : "." }}
      </p>
      <button class="btn" @click="addSleeve">Add sleeve</button>

      <h2 class="pt-2 font-semibold">Policy</h2>
      <div class="grid grid-cols-3 gap-3">
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Rebalancing band (points)</span>
          <input
            type="number"
            class="input"
            aria-label="Band"
            :value="policy.band * 100"
            @change="policy.band = Number(($event.target as HTMLInputElement).value) / 100"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Review months (1-12)</span>
          <input
            class="input"
            aria-label="Review months"
            :value="policy.review_months.join(', ')"
            @change="
              policy.review_months = parseHorizons(
                ($event.target as HTMLInputElement).value,
              ).filter((month) => month <= 12)
            "
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Dollar assets target (%)</span>
          <input
            type="number"
            class="input"
            aria-label="Dollar target"
            :value="policy.usd_target === null ? '' : policy.usd_target * 100"
            @change="
              policy.usd_target = optionalNumber(($event.target as HTMLInputElement).value, 100)
            "
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Cap per stock (%)</span>
          <input
            type="number"
            class="input"
            aria-label="Position cap"
            :value="policy.position_cap * 100"
            @change="policy.position_cap = Number(($event.target as HTMLInputElement).value) / 100"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Cap per sector (%)</span>
          <input
            type="number"
            class="input"
            aria-label="Sector cap"
            :value="policy.sector_cap * 100"
            @change="policy.sector_cap = Number(($event.target as HTMLInputElement).value) / 100"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Benchmark (Yahoo ticker)</span>
          <input v-model="policy.benchmark" class="input" aria-label="Benchmark" />
        </label>
        <label class="col-span-2 flex flex-col gap-1">
          <span class="text-ink-2">Core index funds (exempt from the caps)</span>
          <input
            class="input"
            aria-label="Core funds"
            :value="policy.core.join(', ')"
            @change="policy.core = parseSymbols(($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Fallback CCL</span>
          <input
            type="number"
            class="input"
            aria-label="Fallback CCL"
            :value="policy.fallback_ccl ?? ''"
            @change="
              policy.fallback_ccl = optionalNumber(($event.target as HTMLInputElement).value)
            "
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Trades per month (budget)</span>
          <input
            v-model.number="policy.max_trades_per_month"
            type="number"
            min="0"
            class="input"
            aria-label="Trades per month"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Cost per trade (%)</span>
          <input
            type="number"
            step="0.1"
            class="input"
            aria-label="Cost per trade"
            :value="+(policy.trade_cost_rate * 100).toFixed(3)"
            @change="
              policy.trade_cost_rate = Number(($event.target as HTMLInputElement).value) / 100
            "
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-ink-2">Monthly cost budget (% of portfolio)</span>
          <input
            type="number"
            step="0.05"
            class="input"
            aria-label="Monthly cost budget"
            :value="+(policy.max_monthly_cost * 100).toFixed(3)"
            @change="
              policy.max_monthly_cost = Number(($event.target as HTMLInputElement).value) / 100
            "
          />
        </label>
        <label class="col-span-3 flex flex-col gap-1">
          <span class="text-ink-2">Planned CEDEAR buys (checked for the cheapest route)</span>
          <input
            class="input"
            aria-label="Planned buys"
            :value="policy.planned_buys.join(', ')"
            @change="policy.planned_buys = parseSymbols(($event.target as HTMLInputElement).value)"
          />
        </label>
      </div>
      <div class="flex items-center gap-3">
        <button class="btn btn-primary" @click="savePolicy">Save policy</button>
        <span v-if="notice" class="text-ok" role="status">{{ notice }}</span>
      </div>
    </section>
  </div>
</template>
