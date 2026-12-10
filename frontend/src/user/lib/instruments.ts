/** My instruments: statuses, filters, money and signal formatting (no Vue, unit-tested). */
import type { InstrumentLine, ResultPoint } from "@/user/api/client";

export type StatusFilter = "all" | InstrumentLine["status"];

export const STATUS_LABELS: Record<InstrumentLine["status"], string> = {
  held: "Held",
  closed: "Sold",
  watching: "Watching",
};

export const TREND_LABELS: Record<
  "up" | "down" | "mixed",
  { icon: string; text: string; tone: string }
> = {
  up: { icon: "▲", text: "Up", tone: "text-gain" },
  down: { icon: "▼", text: "Down", tone: "text-loss" },
  mixed: { icon: "◆", text: "Mixed", tone: "text-ink-2" },
};

export function filterLines(
  lines: InstrumentLine[],
  status: StatusFilter,
  query: string,
): InstrumentLine[] {
  const text = query.trim().toUpperCase();
  return lines.filter(
    (line) =>
      (status === "all" || line.status === status) &&
      (!text || line.symbol.includes(text) || (line.name ?? "").toUpperCase().includes(text)),
  );
}

/** A money amount in its currency: "ARS 1,234,567" / "US$ 1,234". */
export function formatMoney(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "-";
  const prefix = currency === "USD" ? "US$" : currency;
  const sign = value < 0 ? "-" : "";
  return `${sign}${prefix} ${Math.round(Math.abs(value)).toLocaleString("en-US")}`;
}

export function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export interface SignalSplit {
  positive: number;
  neutral: number;
  negative: number;
  total: number;
}

/** The positive / neutral / negative counts, or null when the indicators lack them. */
export function signalSplit(
  line: Pick<InstrumentLine, "signals_positive" | "signals_neutral" | "signals_negative">,
): SignalSplit | null {
  const { signals_positive: positive, signals_neutral: neutral, signals_negative: negative } = line;
  if (positive == null || neutral == null || negative == null) return null;
  return { positive, neutral, negative, total: positive + neutral + negative };
}

/** Where a row of My instruments opens: the ticker page's Summary tab. */
export function summaryLink(line: Pick<InstrumentLine, "symbol" | "market">): string {
  const market = line.market === "us" ? "&market=us" : "";
  return `/indicators/${encodeURIComponent(line.symbol)}?tab=summary${market}`;
}

/** Chart points of one result column, oldest first, one per day (later rows win). */
export function resultSeries(
  points: Pick<ResultPoint, "trade_date" | "result" | "realized">[],
  key: "result" | "realized",
): { time: string; value: number }[] {
  const byDay = new Map<string, number>();
  for (const point of points) byDay.set(point.trade_date, point[key]);
  return [...byDay.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([time, value]) => ({ time, value }));
}
