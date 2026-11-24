/** Age of an ISO timestamp as "5m", "3h" or "2d". */
export function ago(iso: string | null | undefined): string {
  if (!iso) return "?";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s >= 86400) return `${Math.floor(s / 86400)}d`;
  if (s >= 3600) return `${Math.floor(s / 3600)}h`;
  return `${Math.max(1, Math.floor(s / 60))}m`;
}

const millis = (when: string | number): number => (typeof when === "number" ? when * 1000 : new Date(when).getTime());

/** Age of an ISO string or unix seconds as "just now", "5m ago", "3h ago" or "2d ago". */
export function relative(when: string | number | null | undefined, now: number = Date.now()): string {
  if (when === null || when === undefined || when === "") return "unknown";
  const t = millis(when);
  if (Number.isNaN(t)) return "unknown";
  const s = (now - t) / 1000;
  if (s < 60) return "just now";
  return `${ago(new Date(t).toISOString())} ago`;
}

/** The full local date and time, for a tooltip beside a relative time. */
export function absolute(when: string | number | null | undefined): string {
  if (when === null || when === undefined || when === "") return "unknown time";
  const t = millis(when);
  return Number.isNaN(t) ? "unknown time" : new Date(t).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

/** "1 draft", "2 drafts". */
export const plural = (n: number, word: string): string => `${n} ${word}${n === 1 ? "" : "s"}`;

/** A report's status badge text. Auto-approved always reads as one clean word, not the raw status line. */
export const statusLabel = (kind: string, label: string): string => (kind === "auto-approved" ? "Auto-approved" : label);

/** Clock time of a unix timestamp in seconds. */
export function clock(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** 1200 -> "1.2k". */
export const compact = (n: number): string => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
