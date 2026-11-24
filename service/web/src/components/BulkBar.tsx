import { Button } from "@/components/ui/button";
import { plural } from "@/lib/format";

/** The bar that appears once `x` selects a task, matching the old UI's four bulk actions. Esc clears it. */
export function BulkBar({
  count,
  onDone,
  onFocus,
  onDeadline,
  onMove,
  onArchive,
  onClear,
}: {
  count: number;
  onDone: () => void;
  onFocus: () => void;
  onDeadline: () => void;
  onMove: () => void;
  onArchive: () => void;
  onClear: () => void;
}) {
  if (count === 0) return null;
  return (
    <div role="toolbar" aria-label="Bulk actions" className="mb-3 flex flex-wrap items-center gap-2 rounded-lg border bg-card px-3 py-2 text-sm shadow-xs">
      <strong className="tabular-nums">{plural(count, "task")} selected</strong>
      <span className="flex-1" />
      <Button variant="outline" size="sm" onClick={onDone}>
        Done
      </Button>
      <Button variant="outline" size="sm" onClick={onFocus}>
        Today
      </Button>
      <Button variant="outline" size="sm" onClick={onDeadline}>
        Deadline
      </Button>
      <Button variant="outline" size="sm" onClick={onMove}>
        Project
      </Button>
      <Button variant="outline" size="sm" onClick={onArchive}>
        Archive
      </Button>
      <Button variant="ghost" size="sm" onClick={onClear}>
        Clear
      </Button>
    </div>
  );
}
