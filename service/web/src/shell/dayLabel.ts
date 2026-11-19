const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

/** The viewer's local calendar day of an ISO date or datetime. A bare date counts as that local day. */
function localDay(iso: string): Date | null {
  const d = DATE_ONLY.test(iso) ? new Date(`${iso}T00:00:00`) : new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

/**
 * A calendar day as words: "Today", "Yesterday", then "Tue, Nov 3". The year follows only when it
 * is not the current year. Uses the viewer's local day. Times that read "5m ago" stay relative.
 */
export function dayLabel(iso: string | null | undefined, now: Date = new Date()): string {
  const day = iso ? localDay(iso) : null;
  if (!day) return "Unknown date";
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const gap = Math.round((today.getTime() - day.getTime()) / 86_400_000);
  if (gap === 0) return "Today";
  if (gap === 1) return "Yesterday";
  return day.toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(day.getFullYear() === today.getFullYear() ? {} : { year: "numeric" }),
  });
}
