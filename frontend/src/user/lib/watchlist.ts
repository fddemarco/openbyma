import { computed, ref } from "vue";
import { api, type TrackedSymbol } from "@/user/api/client";

type Market = TrackedSymbol["market"];

// Shared by every component, so a Watch click in the table also shows in the search box.
const tracked = ref<TrackedSymbol[]>([]);
let loading: Promise<void> | null = null;

async function refresh(): Promise<void> {
  const { data } = await api.GET("/api/instruments/tracked");
  tracked.value = data ?? [];
}

/** My instruments (holdings, traded and watched symbols) and the watch toggle. */
export function useWatchlist() {
  if (!loading) loading = refresh();
  const bySymbol = computed(() => new Map(tracked.value.map((item) => [item.symbol, item])));

  function isMine(symbol: string): boolean {
    return bySymbol.value.has(symbol);
  }

  function isWatched(symbol: string): boolean {
    return (bySymbol.value.get(symbol)?.watched_id ?? null) !== null;
  }

  async function toggle(symbol: string, market: Market = "byma"): Promise<void> {
    const watchedId = bySymbol.value.get(symbol)?.watched_id ?? null;
    if (watchedId !== null)
      await api.DELETE("/api/instruments/watch/{watched_id}", {
        params: { path: { watched_id: watchedId } },
      });
    else await api.POST("/api/instruments/watch", { body: { symbol, market, note: "" } });
    await refresh();
  }

  return { tracked, ready: loading, isMine, isWatched, toggle };
}

/** Forget the loaded list (tests). */
export function resetWatchlist(): void {
  tracked.value = [];
  loading = null;
}
