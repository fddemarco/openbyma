/** Pure helpers for the data coverage calendar (no Vue, unit-tested). */
import type { CoverageDay, DayStatus, SourceKey } from "@/admin/api/client";

/** Icon, label and colors per day status. Status is never shown by color alone. */
export const STATUS: Record<DayStatus, { icon: string; label: string; cls: string }> = {
  complete: { icon: "\u2713", label: "complete", cls: "bg-ok-soft text-ok" },
  partial: { icon: "\u25d0", label: "partial", cls: "bg-warn-soft text-warn" },
  missing: { icon: "\u2715", label: "missing", cls: "bg-danger-soft text-danger" },
  closed: { icon: "\u2013", label: "market closed", cls: "text-ink-3" },
  pending: { icon: "\u00b7", label: "not yet", cls: "text-ink-3" },
};

export const SOURCE_SHORT: Record<SourceKey, string> = { byma: "BYMA", yahoo: "NYSE" };

/** Every ISO date from `a` to `b` inclusive, in either order. */
export function datesBetween(a: string, b: string): string[] {
  const [lo, hi] = a <= b ? [a, b] : [b, a];
  const dates: string[] = [];
  for (let t = Date.parse(`${lo}T00:00:00Z`); t <= Date.parse(`${hi}T00:00:00Z`); t += 86400000) {
    dates.push(new Date(t).toISOString().slice(0, 10));
  }
  return dates;
}

/** Days in `days` where `source` is missing or partial: what a recovery run would fix. */
export function gapDates(days: CoverageDay[], source?: SourceKey): string[] {
  return days
    .filter((d) =>
      d.sources.some(
        (s) =>
          (source === undefined || s.source === source) &&
          (s.status === "missing" || s.status === "partial"),
      ),
    )
    .map((d) => d.date);
}

/** Status counts of one source over the given dates. */
export function countStatuses(
  days: CoverageDay[],
  source: SourceKey,
  dates: string[],
): Partial<Record<DayStatus, number>> {
  const wanted = new Set(dates);
  const counts: Partial<Record<DayStatus, number>> = {};
  for (const d of days) {
    if (!wanted.has(d.date)) continue;
    const status = d.sources.find((s) => s.source === source)?.status;
    if (status) counts[status] = (counts[status] ?? 0) + 1;
  }
  return counts;
}
