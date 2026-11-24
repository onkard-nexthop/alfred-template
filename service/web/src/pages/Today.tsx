import { useState } from "react";
import { Link } from "react-router";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { Button } from "@/components/ui/button";
import { Plus, MessageSquarePlus } from "lucide-react";
import { useHome, useProjects } from "@/api/queries";
import { BulkBar } from "@/components/BulkBar";
import { QuickAdd } from "@/components/QuickAdd";
import { TaskActionDialog } from "@/components/TaskActionDialog";
import { SIDE_CAP, SideList } from "@/components/SideList";
import { TaskRow } from "@/components/TaskRow";
import { TellAlfred } from "@/components/TellAlfred";
import { useTaskKeys } from "@/hooks/useTaskKeys";
import { absolute, relative } from "@/lib/format";
import { iso } from "@/lib/dates";
import { dedupeTasks } from "@/lib/tasklist";
import { CheckNow } from "@/shell/CheckNow";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

const NO_PROJECT = "unassigned";

type Group = { label?: string; href?: string; tasks: TaskSummary[]; showProject: boolean };
type Section = { title: string; groups: Group[] };

export default function Today() {
  return (
    <DataGuard what="Today">
      <TodayPage />
    </DataGuard>
  );
}

function TodayPage() {
  const { data, error, refetch, isFetching } = useHome();
  const { data: projectRows } = useProjects();
  const projects = Object.fromEntries((projectRows ?? []).map((p) => [p.slug, p.name]));

  const buckets = data?.timeline ?? [];
  const columns = [...(data?.projects ?? [])].sort((a, b) => Number(a.slug === NO_PROJECT) - Number(b.slug === NO_PROJECT));
  // Each task shows once down the main column, in the order the sections run.
  const [overdue, focus, ranked, ...rest] = dedupeTasks([
    data?.overdue ?? [],
    data?.focus ?? [],
    data?.ranked ?? [],
    ...buckets.map((b) => b.tasks),
    ...columns.map((c) => c.tasks),
  ]);
  const timelineTasks = rest.slice(0, buckets.length);
  const projectTasks = rest.slice(buckets.length);
  const merged = [...overdue, ...focus, ...ranked, ...timelineTasks.flat(), ...projectTasks.flat()];
  const [sideAll, setSideAll] = useState<Record<string, boolean>>({});
  const side = data
    ? [
        { title: "Reviews", tasks: data.reviews.rest },
        { title: "Reading", tasks: [...data.reading.review, ...data.reading.rest] },
      ].filter((l) => l.tasks.length > 0)
    : [];
  const sideShown = side.map((l) => (sideAll[l.title] ? l.tasks : l.tasks.slice(0, SIDE_CAP)));
  // The cursor walks the main column first, then the side rows that are on screen.
  const keyTasks = [...merged, ...sideShown.flat()];
  const keys = useTaskKeys(keyTasks, data?.today ?? iso(new Date()));

  const header = (
    <PageHeader
      description="What's on for you today."
      actions={
        <>
          <CheckNow />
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
        <QueryError what="Today" error={error} retrying={isFetching} onRetry={() => void refetch()} />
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

  const sections: Section[] = [
    { title: "Overdue", groups: [{ tasks: overdue, showProject: true }] },
    { title: "Today", groups: [{ tasks: focus, showProject: true }] },
    { title: "Unranked and ranked", groups: [{ tasks: ranked, showProject: true }] },
    {
      title: "Timeline",
      groups: buckets.map((b, i) => ({ label: b.label, tasks: timelineTasks[i], showProject: true })),
    },
    {
      title: "By project",
      groups: columns.map((c, i) =>
        c.slug === NO_PROJECT
          ? { label: "No project", tasks: projectTasks[i], showProject: false }
          : { label: c.name, href: `/projects/${c.slug}`, tasks: projectTasks[i], showProject: false },
      ),
    },
  ]
    .map((sec) => ({ ...sec, groups: sec.groups.filter((g) => g.tasks.length > 0) }))
    .filter((sec) => sec.groups.length > 0);
  let offset = 0;

  return (
    <div>
      {header}
      <BulkBar
        count={keys.selected.size}
        onDone={() => keys.bulk("status", "done")}
        onFocus={() => keys.bulk("focus_today", data.today)}
        onDeadline={() => keys.setAction({ kind: "deadline", tasks: keyTasks.filter((t) => keys.selected.has(t.id)) })}
        onMove={() => keys.setAction({ kind: "move", tasks: keyTasks.filter((t) => keys.selected.has(t.id)) })}
        onArchive={keys.archiveSelected}
        onClear={keys.clearSelection}
      />
      {merged.length === 0 && side.length === 0 && (
        <EmptyState title="Nothing due today">Add the first task, or tell Alfred something.</EmptyState>
      )}
      <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_18rem] xl:grid-cols-[minmax(0,1fr)_22rem] 2xl:grid-cols-[minmax(0,1fr)_24rem] lg:items-start lg:gap-8">
        <div className="min-w-0">
      <div aria-label="Today's tasks" className="flex flex-col gap-6">
        {sections.map((sec) => (
          <section key={sec.title}>
            <h2 className="mb-2 px-2 text-base font-semibold">{sec.title}</h2>
            {sec.groups.map((g) => {
              const start = offset;
              offset += g.tasks.length;
              return (
                <div key={g.label ?? sec.title} className={g.label ? "mb-4 last:mb-0" : undefined}>
                  {g.label && (
                    <h3 className="mb-0.5 px-2 text-[13px] font-semibold text-muted-foreground">
                      {g.href ? (
                        <Link to={g.href} className="hover:underline">
                          {g.label}
                        </Link>
                      ) : (
                        g.label
                      )}
                    </h3>
                  )}
                  <div role="list" aria-label={g.label ? `${sec.title}: ${g.label}` : sec.title}>
                    {g.tasks.map((t, i) => (
                      <TaskRow
                        key={t.id}
                        task={t}
                        showProject={g.showProject}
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
                </div>
              );
            })}
          </section>
        ))}
      </div>
        {data.pending.length > 0 && (
          <section className="mt-6">
            <h2 className="mb-1 px-2 text-base font-semibold">Being written</h2>
            <ul className="flex flex-col gap-0.5 text-xs text-muted-foreground">
              {data.pending.map((p) => (
                <li key={p.intent_id} className="truncate">
                  {p.target_title || p.target ? `${p.target_title || p.target}: ${p.desc}` : p.desc}
                  {p.ts && (
                    <span className="ml-1 tabular-nums" title={absolute(p.ts)}>
                      · {relative(p.ts)}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
        </div>
        {side.length > 0 && (
          <aside aria-label="Reviews and reading" className="mt-6 flex flex-col gap-4 lg:mt-0">
            {side.map((l, i) => (
              <SideList
                key={l.title}
                title={l.title}
                tasks={sideShown[i]}
                total={l.tasks.length}
                expanded={!!sideAll[l.title]}
                onToggle={() => setSideAll((m) => ({ ...m, [l.title]: !m[l.title] }))}
                keys={keys}
                start={merged.length + sideShown.slice(0, i).reduce((n, t) => n + t.length, 0)}
              />
            ))}
          </aside>
        )}
      </div>
      <QuickAdd open={keys.quickAdd} onOpenChange={keys.setQuickAdd} projects={projects} />
      <TellAlfred open={keys.tellAlfred} onOpenChange={keys.setTellAlfred} />
      <TaskActionDialog target={keys.action} projects={projects} onClose={() => keys.setAction(null)} onSetDeadline={keys.setDeadline} onMove={keys.move} />
    </div>
  );
}
