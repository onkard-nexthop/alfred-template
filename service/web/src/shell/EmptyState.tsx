import type { ReactNode } from "react";

/** A list or page with no data. One sentence says what is missing. */
export function EmptyState({ title, children, action }: { title?: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed px-4 py-8 text-center text-sm text-muted-foreground">
      {title && <strong className="font-semibold text-foreground">{title}</strong>}
      <p>{children}</p>
      {action}
    </div>
  );
}
