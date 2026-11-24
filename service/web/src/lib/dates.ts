/**
 * Date helpers for quick add, the deadline picker and due chips. "Today" is always passed in
 * (the caller's local clock) rather than read globally, so these stay pure and testable.
 */

const DOW = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
const DOW_LONG = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

export function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function fromIso(s: string): Date {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}

export function addDays(d: Date, n: number): Date {
  const x = new Date(d.getTime());
  x.setDate(x.getDate() + n);
  return x;
}

export function dayDiff(a: string, b: string): number {
  return Math.round((fromIso(a).getTime() - fromIso(b).getTime()) / 86400000);
}

function weekdayIndex(word: string): number {
  const w = word.toLowerCase();
  for (let i = 0; i < 7; i++) {
    if (w === DOW[i] || w === DOW_LONG[i] || (w.length >= 3 && DOW_LONG[i].indexOf(w) === 0)) return i;
  }
  return -1;
}

/**
 * Returns an ISO date, "" for an empty phrase (clears the deadline), or null when the phrase
 * does not name exactly one date. Mirrors the old quick-add and deadline-picker parser.
 */
export function parseWhen(text: string, today: Date): string | null {
  const t = String(text || "").trim().toLowerCase().replace(/\s+/g, " ");
  if (!t) return "";
  let m: RegExpMatchArray | null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(t)) return Number.isNaN(fromIso(t).getTime()) ? null : t;
  if (t === "today" || t === "tod" || t === "now") return iso(today);
  if (t === "tomorrow" || t === "tom" || t === "tmr" || t === "tmrw") return iso(addDays(today, 1));
  if (t === "yesterday") return iso(addDays(today, -1));
  if ((m = t.match(/^(?:in )?\+?(\d{1,3}) ?(d|day|days|w|wk|week|weeks|m|mo|month|months)$/))) {
    const n = Number(m[1]);
    const u = m[2][0];
    if (u === "d") return iso(addDays(today, n));
    if (u === "w") return iso(addDays(today, 7 * n));
    const x = new Date(today.getTime());
    x.setMonth(x.getMonth() + n);
    return iso(x);
  }
  const nextMonday = addDays(today, ((8 - today.getDay()) % 7) || 7);
  if (t === "next week" || t === "nw") return iso(nextMonday);
  if (t === "eow" || t === "end of week") return iso(addDays(today, (5 - today.getDay() + 7) % 7));
  if (t === "eom" || t === "end of month") return iso(new Date(today.getFullYear(), today.getMonth() + 1, 0));
  if ((m = t.match(/^next (\w+)$/))) {
    const wd = weekdayIndex(m[1]);
    if (wd < 0) return null;
    return iso(addDays(nextMonday, (wd + 6) % 7));
  }
  const wd2 = weekdayIndex(t);
  if (wd2 >= 0) {
    const ahead = (wd2 - today.getDay() + 7) % 7 || 7;
    return iso(addDays(today, ahead));
  }
  let mi = -1;
  let day = 0;
  let year = 0;
  if ((m = t.match(/^([a-z]{3,9})\.? (\d{1,2})(?:,? (\d{4}))?$/))) {
    mi = MON.indexOf(m[1].slice(0, 3));
    day = Number(m[2]);
    year = Number(m[3] || 0);
  } else if ((m = t.match(/^(\d{1,2}) ([a-z]{3,9})\.?(?: (\d{4}))?$/))) {
    mi = MON.indexOf(m[2].slice(0, 3));
    day = Number(m[1]);
    year = Number(m[3] || 0);
  }
  if (mi >= 0 && day >= 1 && day <= 31) {
    const y = year || today.getFullYear();
    let d = new Date(y, mi, day);
    if (d.getMonth() !== mi) return null;
    if (!year && d < today) d = new Date(y + 1, mi, day);
    return iso(d);
  }
  return null;
}

/** "Friday, Oct 3" (year appended when it differs from today's). */
export function niceDate(s: string, today: Date, withYear = true): string {
  if (!s) return "";
  const d = fromIso(s);
  let out = `${cap(DOW[d.getDay()])}, ${cap(MON[d.getMonth()])} ${d.getDate()}`;
  if (withYear && d.getFullYear() !== today.getFullYear()) out += `, ${d.getFullYear()}`;
  return out;
}

const cap = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);

export interface DueChip {
  cls: "overdue" | "today" | "soon" | "week" | "later";
  label: string;
}

/** Mirrors the server's due_info, so the chip in the UI matches what the API already marks overdue. */
export function dueChip(s: string, today: Date): DueChip | null {
  if (!s) return null;
  const delta = dayDiff(s, iso(today));
  const d = fromIso(s);
  if (delta < 0) return { cls: "overdue", label: delta === -1 ? "Yesterday" : `${-delta}d overdue` };
  if (delta === 0) return { cls: "today", label: "Today" };
  if (delta === 1) return { cls: "soon", label: "Tomorrow" };
  if (delta < 7) return { cls: "week", label: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getDay()] };
  return { cls: "later", label: `${cap(MON[d.getMonth()])} ${d.getDate()}` };
}
