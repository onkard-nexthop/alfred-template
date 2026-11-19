import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { MessageSquarePlus, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useBoard, useProjects } from "@/api/queries";
import { BulkBar } from "@/components/BulkBar";
import { QuickAdd } from "@/components/QuickAdd";
import { TaskActionDialog } from "@/components/TaskActionDialog";
import { TaskRow } from "@/components/TaskRow";
import { TellAlfred } from "@/components/TellAlfred";
import { useTaskKeys } from "@/hooks/useTaskKeys";
import { iso } from "@/lib/dates";
import { dedupeTasks } from "@/lib/tasklist";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { FilterInput } from "@/components/FilterInput";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];
type View = "list" | "projects" | "timeline" | "reading" | "reviews";
const VIEWS: { value: View; label: string }[] = [
  { value: "list", label: "List" },
  { value: "projects", label: "Projects" },
  { value: "timeline", label: "Timeline" },
  { value: "reading", label: "Reading" },
  { value: "reviews", label: "Review list" },
];

export default function Board() {
  return (
    <DataGuard what="the board">
      <BoardPage />
    </DataGuard>
  );
}

function TaskList({ tasks, title, keys, start, showProject = true }: { tasks: TaskSummary[]; title?: string; keys: ReturnType<typeof useTaskKeys>; start: number; showProject?: boolean }) {
  if (tasks.length === 0) return null;
  return (
    <section className="mb-4">
      {title && <h3 className="mb-1 px-2 text-[13px] font-semibold text-muted-foreground">{title}</h3>}
      <div role="list" aria-label={title}>
        {tasks.map((t, i) => (
          <TaskRow
            key={t.id}
            task={t}
            showProject={showProject}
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
    </section>
  );
}

function BoardPage() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("view");
  const view: View = (VIEWS.some((v) => v.value === raw) ? raw : "list") as View;
  const { data, error, refetch, isFetching } = useBoard();
  const { data: projectRows } = useProjects();
  const projects = Object.fromEntries((projectRows ?? []).map((p) => [p.slug, p.name]));
  const [filter, setFilter] = useState("");

  const groupLists = useMemo(() => {
    if (!data) return [];
    switch (view) {
      case "projects":
        return data.columns.map((c) => ({ title: c.name as string | undefined, tasks: c.tasks }));
      case "timeline":
        return data.timeline.map((b) => ({ title: b.label as string | undefined, tasks: b.tasks }));
      case "reading":
        return [
          { title: "To review" as string | undefined, tasks: data.reading.review },
          { title: "Rest" as string | undefined, tasks: data.reading.rest },
        ];
      case "reviews":
        return [{ title: undefined as string | undefined, tasks: data.reviews.rest }];
      default: {
        const [overdue, focus, ranked, deprioritized] = dedupeTasks([data.overdue, data.focus, data.ranked, data.deprioritized]);
        return [
          { title: "Overdue" as string | undefined, tasks: overdue },
          { title: "Today" as string | undefined, tasks: focus },
          { title: "Ranked" as string | undefined, tasks: ranked },
          { title: "Deprioritized" as string | undefined, tasks: deprioritized },
        ];
      }
    }
  }, [view, data]);

  const q = filter.trim().toLowerCase();
  const filtered = q ? groupLists.map((g) => ({ ...g, tasks: g.tasks.filter((t) => t.title.toLowerCase().includes(q)) })) : groupLists;
  const visible = filtered.filter((g) => g.tasks.length > 0);
  const flat = visible.flatMap((g) => g.tasks);
  const keys = useTaskKeys(flat, data?.today ?? iso(new Date()));
  let offset = 0;

  const header = (
    <PageHeader
      description="Every active task, grouped by deadline and rank."
      actions={
        <>
          <Button variant="outline" size="sm" onClick={() => keys.setTellAlfred(true)}>
            <MessageSquarePlus aria-hidden="true" />
            Tell Alfred
          </Button>
          <Button size="sm" onClick={() => keys.setQuickAdd(true)}>
            <Plus aria-hidden="true" />
            New task
          </Button>
        </>
      }
    />
  );

  if (error && !data) {
    return (
      <div>
        {header}
        <QueryError what="the board" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (!data) {
    return (
      <div>
        {header}
        <RowsSkeleton />
      </div>
    );
  }

  return (
    <div>
      {header}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Tabs value={view} onValueChange={(v) => setParams(v === "list" ? {} : { view: v }, { replace: true })}>
          <TabsList className="rounded-md border bg-card p-0 group-data-[orientation=horizontal]/tabs:h-8">
            {VIEWS.map((v) => (
              <TabsTrigger
                key={v.value}
                value={v.value}
                className="h-[30px] flex-none rounded-none px-3 text-xs text-muted-foreground first:rounded-l-[5px] last:rounded-r-[5px] hover:bg-accent data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-none"
              >
                {v.label}
              </TabsTrigger>
            ))}
          </TabsList>
          {VIEWS.map((v) => (
            <TabsContent key={v.value} value={v.value} forceMount hidden />
          ))}
        </Tabs>
        <FilterInput noun="tasks" value={filter} onChange={setFilter} />
      </div>
      <BulkBar
        count={keys.selected.size}
        onDone={() => keys.bulk("status", "done")}
        onFocus={() => keys.bulk("focus_today", data?.today ?? iso(new Date()))}
        onDeadline={() => keys.setAction({ kind: "deadline", tasks: flat.filter((t) => keys.selected.has(t.id)) })}
        onMove={() => keys.setAction({ kind: "move", tasks: flat.filter((t) => keys.selected.has(t.id)) })}
        onArchive={keys.archiveSelected}
        onClear={keys.clearSelection}
      />
      {visible.length === 0 &&
        (q ? (
          <EmptyState
            title="No matches"
            action={
              <Button variant="outline" size="sm" onClick={() => setFilter("")}>
                Clear filters
              </Button>
            }
          >
            No task matches that filter.
          </EmptyState>
        ) : (
          <EmptyState title="No tasks yet">Add the first task to this view.</EmptyState>
        ))}
      {visible.map((g, gi) => {
        const start = offset;
        offset += g.tasks.length;
        return <TaskList key={g.title ?? gi} title={g.title} tasks={g.tasks} keys={keys} start={start} showProject={view !== "projects"} />;
      })}
      <QuickAdd open={keys.quickAdd} onOpenChange={keys.setQuickAdd} projects={projects} />
      <TellAlfred open={keys.tellAlfred} onOpenChange={keys.setTellAlfred} />
      <TaskActionDialog target={keys.action} projects={projects} onClose={() => keys.setAction(null)} onSetDeadline={keys.setDeadline} onMove={keys.move} />
    </div>
  );
}
