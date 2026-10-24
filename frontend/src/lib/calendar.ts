/** Pure helpers for the data calendar (no Vue, unit-tested). */

/** ISO date `YYYY-MM-DD` for a local calendar date (no timezone shifts). */
export function isoDate(year: number, month: number, day: number): string {
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

/** Last day of a month (1-12). */
export function daysInMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

/** Weeks (Monday first) of ISO dates for a month; `null` pads the edges. */
export function monthGrid(year: number, month: number): (string | null)[][] {
  const first = new Date(Date.UTC(year, month - 1, 1)).getUTCDay(); // 0 = Sunday
  const lead = (first + 6) % 7; // Monday-first offset
  const cells: (string | null)[] = Array(lead).fill(null);
  for (let d = 1; d <= daysInMonth(year, month); d++) cells.push(isoDate(year, month, d));
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

/** `{year, month}` shifted by `delta` months. */
export function addMonths(year: number, month: number, delta: number) {
  const index = year * 12 + (month - 1) + delta;
  return { year: Math.floor(index / 12), month: (index % 12) + 1 };
}

/**
 * Sequential shade bucket for "tickers traded that day": 0 = none, 1..4 = light..dark,
 * relative to the busiest day shown.
 */
export function shadeBucket(traded: number, maxTraded: number): 0 | 1 | 2 | 3 | 4 {
  if (traded <= 0 || maxTraded <= 0) return 0;
  return Math.min(4, Math.max(1, Math.ceil((4 * traded) / maxTraded))) as 1 | 2 | 3 | 4;
}

/**
 * One-hue blue ramp (steps 250/400/550/700 of the dataviz reference palette),
 * validated as an ordinal ramp on white. Text ink switches to white on the dark steps.
 */
export const SHADES = [
  { bg: "#ffffff", ink: "#0b0b0b" },
  { bg: "#86b6ef", ink: "#0b0b0b" },
  { bg: "#3987e5", ink: "#0b0b0b" },
  { bg: "#1c5cab", ink: "#ffffff" },
  { bg: "#0d366b", ink: "#ffffff" },
] as const;

/** Upper bound (inclusive) of each bucket, for the legend: `["1–15", "16–29", ...]`. */
export function bucketRanges(maxTraded: number): string[] {
  if (maxTraded <= 0) return [];
  const bounds = [1, 2, 3, 4].map((b) => Math.floor((b * maxTraded) / 4));
  return bounds.map((hi, i) => {
    const lo = i === 0 ? 1 : bounds[i - 1]! + 1;
    return lo >= hi ? `${hi}` : `${lo}–${hi}`;
  });
}

/** Signed percent from a fraction: `0.0145 -> "+1.5%"`. */
export function formatPct(fraction: number | null | undefined, digits = 1): string {
  if (fraction === null || fraction === undefined || Number.isNaN(fraction)) return "—";
  const pct = fraction * 100;
  const sign = pct > 0 ? "+" : pct < 0 ? "−" : "";
  return `${sign}${Math.abs(pct).toFixed(digits)}%`;
}

/** Compact number: `15820000000 -> "15.8B"`. */
export function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(
    value,
  );
}
