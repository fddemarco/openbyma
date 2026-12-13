<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useRouter } from "vue-router";
import { api, type SearchResult } from "@/user/api/client";
import { useWatchlist } from "@/user/lib/watchlist";

const DEBOUNCE_MS = 150;

// By default a pick opens the ticker page; with `navigate` off it is emitted instead.
const props = withDefaults(defineProps<{ navigate?: boolean; placeholder?: string }>(), {
  navigate: true,
  placeholder: "Search ticker, company or local ticker",
});
const emit = defineEmits<{ pick: [result: SearchResult] }>();

const router = useRouter();
const watchlist = useWatchlist();
const query = ref("");
const results = ref<SearchResult[]>([]);
const open = ref(false);
const active = ref(-1);
const listId = useId();
let timer: ReturnType<typeof setTimeout> | undefined;
let latestRequest = 0;

const activeId = computed(() =>
  active.value >= 0 ? `${listId}-option-${active.value}` : undefined,
);

async function fetchResults(text: string) {
  const request = ++latestRequest;
  const { data } = await api.GET("/api/search", { params: { query: { q: text, limit: 8 } } });
  // Answers can arrive out of order; only the latest keystroke counts.
  if (request !== latestRequest) return;
  results.value = data ?? [];
  active.value = results.value.length ? 0 : -1;
  open.value = true;
}

watch(query, (text) => {
  clearTimeout(timer);
  const trimmed = text.trim();
  if (!trimmed) {
    results.value = [];
    open.value = false;
    return;
  }
  timer = setTimeout(() => fetchResults(trimmed), DEBOUNCE_MS);
});

function choose(result: SearchResult | undefined) {
  if (!result) return;
  open.value = false;
  query.value = "";
  if (!props.navigate) {
    emit("pick", result);
    return;
  }
  router.push({ path: `/indicators/${result.symbol}`, query: { settlement: result.settlement } });
}

function toggleActive() {
  const result = results.value[active.value];
  if (result) watchlist.toggle(result.symbol);
}

function move(step: number) {
  if (!results.value.length) return;
  open.value = true;
  active.value = (active.value + step + results.value.length) % results.value.length;
}

function describe(result: SearchResult): string {
  return [result.name, result.local_symbol && `local ${result.local_symbol}`, result.panel]
    .filter(Boolean)
    .join(" \u00b7 ");
}
</script>

<template>
  <div class="relative w-full max-w-xs">
    <label class="sr-only" :for="`${listId}-input`">Search tickers</label>
    <input
      :id="`${listId}-input`"
      v-model="query"
      class="input"
      type="search"
      role="combobox"
      autocomplete="off"
      :placeholder="placeholder"
      :aria-expanded="open"
      :aria-controls="listId"
      :aria-activedescendant="activeId"
      aria-autocomplete="list"
      @keydown.down.prevent="move(1)"
      @keydown.up.prevent="move(-1)"
      @keydown.enter.prevent="choose(results[active])"
      @keydown.alt.w.prevent="toggleActive"
      @keydown.escape="open = false"
      @blur="open = false"
      @focus="open = results.length > 0"
    />
    <ul
      v-show="open"
      :id="listId"
      role="listbox"
      class="absolute top-full right-0 left-0 z-30 mt-1 max-h-80 overflow-y-auto rounded-md border border-line bg-surface py-1 text-sm shadow-lg"
    >
      <li v-if="!results.length" class="px-3 py-2 text-ink-2">No ticker starts with that.</li>
      <li
        v-for="(result, index) in results"
        :id="`${listId}-option-${index}`"
        :key="`${result.symbol}|${result.settlement}`"
        role="option"
        :aria-selected="index === active"
        class="flex cursor-pointer items-baseline justify-between gap-2 px-3 py-1.5"
        :class="index === active ? 'bg-accent-soft' : ''"
        @mousedown.prevent="choose(result)"
        @mouseenter="active = index"
      >
        <span>
          <span class="font-semibold">{{ result.symbol }}</span>
          <span class="ml-2 text-xs text-ink-2">{{ describe(result) }}</span>
        </span>
        <span class="flex items-baseline gap-2">
          <span
            class="text-xs"
            :class="result.has_indicators ? 'text-ink-2' : 'text-ink-3'"
            :title="
              result.has_indicators ? 'Indicators available' : 'No indicators yet (no candles)'
            "
            >{{ result.has_indicators ? "\u25c6 indicators" : "\u25c7 no data" }}</span
          >
          <button
            type="button"
            tabindex="-1"
            :class="
              watchlist.isWatched(result.symbol) ? 'text-accent' : 'text-ink-3 hover:text-ink'
            "
            :aria-pressed="watchlist.isWatched(result.symbol)"
            :aria-label="`Watch ${result.symbol}`"
            :title="
              watchlist.isWatched(result.symbol)
                ? 'On My instruments: click to stop watching'
                : 'Watch on My instruments (Alt+W in the search box)'
            "
            @mousedown.prevent.stop="watchlist.toggle(result.symbol)"
          >
            <template v-if="watchlist.isWatched(result.symbol)">&#x2605;</template>
            <template v-else>&#x2606;</template>
          </button>
        </span>
      </li>
    </ul>
  </div>
</template>
