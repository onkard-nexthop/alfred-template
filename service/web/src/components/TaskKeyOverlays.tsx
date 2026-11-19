import { BulkBar } from "@/components/BulkBar";
import { QuickAdd } from "@/components/QuickAdd";
import { TaskActionDialog } from "@/components/TaskActionDialog";
import { TellAlfred } from "@/components/TellAlfred";
import type { useTaskKeys } from "@/hooks/useTaskKeys";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

/** The bulk bar and the dialogs that `useTaskKeys` opens, for pages that list tasks beside other content. */
export function TaskKeyOverlays({
  keys,
  tasks,
  today,
  projects,
  defaultProject,
}: {
  keys: ReturnType<typeof useTaskKeys>;
  tasks: TaskSummary[];
  today: string;
  projects: Record<string, string>;
  defaultProject?: string;
}) {
  const picked = () => tasks.filter((t) => keys.selected.has(t.id));
  return (
    <>
      <BulkBar
        count={keys.selected.size}
        onDone={() => keys.bulk("status", "done")}
        onFocus={() => keys.bulk("focus_today", today)}
        onDeadline={() => keys.setAction({ kind: "deadline", tasks: picked() })}
        onMove={() => keys.setAction({ kind: "move", tasks: picked() })}
        onArchive={keys.archiveSelected}
        onClear={keys.clearSelection}
      />
      <QuickAdd open={keys.quickAdd} onOpenChange={keys.setQuickAdd} projects={projects} defaultProject={defaultProject} />
      <TellAlfred open={keys.tellAlfred} onOpenChange={keys.setTellAlfred} />
      <TaskActionDialog target={keys.action} projects={projects} onClose={() => keys.setAction(null)} onSetDeadline={keys.setDeadline} onMove={keys.move} />
    </>
  );
}
