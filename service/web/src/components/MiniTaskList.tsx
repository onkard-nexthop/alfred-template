import { EmptyState } from "@/shell/EmptyState";
import { TaskRow } from "@/components/TaskRow";
import type { useTaskKeys } from "@/hooks/useTaskKeys";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

/**
 * The task list on a project or person page. The rows are the same `TaskRow` as Today and Board,
 * and the page's one `useTaskKeys` drives them. `start` is the index of the first row in the
 * page's key list. Opening a row shows the task drawer over this page.
 */
export function MiniTaskList({
  tasks,
  empty,
  keys,
  start = 0,
  label,
}: {
  tasks: TaskSummary[];
  empty: string;
  keys: ReturnType<typeof useTaskKeys>;
  start?: number;
  label?: string;
}) {
  if (tasks.length === 0) return <EmptyState>{empty}</EmptyState>;
  return (
    <div role="list" aria-label={label} className="rounded-xl border p-1" data-list>
      {tasks.map((t: TaskSummary, i: number) => (
        <TaskRow
          key={t.id}
          task={t}
          cursorProps={keys.cursor.itemProps(start + i)}
          selecting={keys.selecting}
          selected={keys.selected.has(t.id)}
          onToggleSelect={() => keys.toggleSelect(t.id)}
          onOpen={() => keys.open(start + i)}
          onToggleDone={() => keys.toggleDone(t)}
          onToggleFocus={() => keys.toggleFocus(t)}
          onDeadline={() => keys.setAction({ kind: "deadline", tasks: [t] })}
          onMove={() => keys.setAction({ kind: "move", tasks: [t] })}
          onArchive={() => keys.archive([t])}
        />
      ))}
    </div>
  );
}
