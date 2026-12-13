/** The daily update: times in the market's own timezone (no Vue, unit-tested). */

const MARKET_TIME = new Intl.DateTimeFormat("en-GB", {
  timeZone: "America/Argentina/Buenos_Aires",
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** "2026-12-11T21:30:00Z" -> "Fri 11 Dec, 18:30" (Buenos Aires). */
export function formatMarketTime(iso: string): string {
  const parts = Object.fromEntries(
    MARKET_TIME.formatToParts(new Date(iso)).map((part) => [part.type, part.value]),
  );
  return `${parts.weekday} ${parts.day} ${parts.month}, ${parts.hour}:${parts.minute}`;
}
