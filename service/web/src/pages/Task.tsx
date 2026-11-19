import { isNotFound } from "@/api/api";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, type Location } from "react-router";
import { Check, Circle, ExternalLink, Star, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { RichHtml } from "@/components/RichHtml";
import { Skeleton } from "@/components/ui/skeleton";
import { useProjects, useTask } from "@/api/queries";
import { DescriptionEditor } from "@/components/DescriptionEditor";
import { NoteBox } from "@/components/NoteBox";
import { TaskActionDialog, type TaskAction } from "@/components/TaskActionDialog";
import { useArchive, useCancelIntent, useDescribeTask, useSetField, useTaskNote } from "@/hooks/useTaskActions";
import { absolute, relative } from "@/lib/format";
import { iso } from "@/lib/dates";
import { nextAfter, stepId } from "@/lib/tasklist";
import { isTyping } from "@/shell/useHotkeys";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { QueryError } from "@/shell/QueryError";
import { Tip } from "@/shell/Tip";

export default function Task() {
  return (
    <DataGuard what="the task">
      <TaskPage />
    </DataGuard>
  );
}

function TaskPage() {
  const { taskId = "" } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { data, error, refetch, isLoading, isFetching } = useTask(taskId);
  const { data: projectRows } = useProjects();
  const projects = Object.fromEntries((projectRows ?? []).map((p) => [p.slug, p.name]));

  const setField = useSetField();
  const archiver = useArchive();
  const describe = useDescribeTask();
  const addNote = useTaskNote();
  const cancelIntent = useCancelIntent();

  const [action, setAction] = useState<TaskAction>(null);
  const [scrolled, setScrolled] = useState(false);
  const today = iso(new Date());

  const state = location.state as { ids?: string[]; background?: Location } | null;
  const ids = state?.ids;
  const background = state?.background;
  // Opened from a list (Today, Board, a project or person page): return to that page, with its
  // cursor set back on this task. Opened directly (a bookmark, a refresh): there is no page
  // behind the drawer to return to, so fall back to the board.
  const leave = (restoreCursorId: string) =>
    background
      ? void navigate(`${background.pathname}${background.search}`, { replace: true, state: { restoreCursorId } })
      : void navigate("/board");
  const close = () => leave(taskId);
  // After done or archive the task is finished: close the drawer and put the list cursor on the
  // task that followed it (the previous one for the last task).
  const finish = () => leave((ids && nextAfter(ids, taskId)) || taskId);

  const step = (dir: 1 | -1) => {
    const next = ids ? stepId(ids, taskId, dir) : undefined;
    if (next) void navigate(`/tasks/${next}`, { state: { ids, background }, replace: true });
  };


  // The shell's single-letter keys skip an open dialog, so the drawer binds its own. They listen on
  // the window, because after Esc leaves the note box the focus sits on the page body.
  const toggleDone = () => {
    if (!data) return;
    const done = data.status === "done";
    setField.mutate({ id: data.id, field: "status", value: done ? "open" : "done", base: data.status, what: data.title });
    if (!done) finish();
  };
  const archive = () => {
    if (!data) return;
    archiver.archive([data.id], data.title);
    finish();
  };
  const drawerKey = useRef<(e: KeyboardEvent) => void>(() => undefined);
  drawerKey.current = (e) => {
    if (!data || e.metaKey || e.ctrlKey || e.altKey || e.isComposing || isTyping(e.target) || action) return;
    if (document.querySelectorAll('[role="dialog"][data-state="open"], [role="alertdialog"][data-state="open"]').length > 1) return;
    const k = e.key.toLowerCase();
    if (k === "[") step(-1);
    else if (k === "]") step(1);
    else if (k === "d") toggleDone();
    else if (k === "f") setField.mutate({ id: data.id, field: "focus_today", value: data.focus ? "" : today, base: data.focus ? today : "", what: data.title });
    else if (k === "s") setAction({ kind: "deadline", tasks: [data] });
    else if (k === "m") setAction({ kind: "move", tasks: [data] });
    else if (k === "a" && data.status !== "archived") archive();
    else return;
    e.preventDefault();
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => drawerKey.current(e);
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  if (!data) {
    const failed = Boolean(error) && !isLoading;
    return (
      <Sheet open onOpenChange={(o) => !o && close()}>
        <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-xl">
          <SheetHeader>
            <SheetTitle className="sr-only">{failed ? "Task failed to load" : "Loading task"}</SheetTitle>
          </SheetHeader>
          {failed && isNotFound(error) ? (
            <div className="px-4">
              <EmptyState
                title="Task not found"
                action={
                  <Button variant="outline" size="sm" onClick={close}>
                    {background ? "Close" : "Back to Board"}
                  </Button>
                }
              >
                No task has this address.
              </EmptyState>
            </div>
          ) : failed ? (
            <div className="px-4">
              <QueryError what="the task" error={error} retrying={isFetching} onRetry={() => void refetch()} />
            </div>
          ) : (
            <div aria-busy="true" aria-label="Loading" className="flex flex-col gap-3 px-4">
              <Skeleton className="h-6 w-2/3" />
              <Skeleton className="h-32 w-full" />
            </div>
          )}
        </SheetContent>
      </Sheet>
    );
  }

  const done = data.status === "done";

  // Radix closes the drawer on Esc before the field sees it. In the note box the first Esc only
  // leaves the box (the text stays), so the drawer's keys work. The next Esc closes the drawer.
  const onEscapeKeyDown = (e: KeyboardEvent) => {
    const el = document.activeElement;
    if (el instanceof HTMLElement && el.closest("[data-note-box]")) {
      e.preventDefault();
      el.blur();
    }
  };
  return (
    <Sheet open onOpenChange={(o) => !o && close()}>
      <SheetContent side="right" className="w-full gap-0 overflow-hidden sm:max-w-xl" onEscapeKeyDown={onEscapeKeyDown}>
        <div data-drawer-head data-scrolled={scrolled} className={`shrink-0 border-b bg-background transition-shadow ${scrolled ? "border-border shadow-sm" : "border-transparent"}`}>
        <SheetHeader>
          <div className="flex items-center gap-2 pr-8">
            <Tip label={done ? "Mark not done (d)" : "Mark done (d)"}>
              <Button
                variant="outline"
                size="icon"
                aria-label={done ? "Mark not done" : "Mark done"}
                onClick={toggleDone}
              >
                {done ? <Check aria-hidden="true" /> : <Circle aria-hidden="true" />}
              </Button>
            </Tip>
            <SheetTitle className="min-w-0 flex-1 truncate text-base" dangerouslySetInnerHTML={{ __html: data.title_html }} />
            <Tip label={data.focus ? "Remove from today (f)" : "Add to today (f)"}>
              <Button
                variant="ghost"
                size="icon"
                aria-label={data.focus ? "Remove from today" : "Add to today"}
                className={data.focus ? "text-brand" : undefined}
                onClick={() => setField.mutate({ id: data.id, field: "focus_today", value: data.focus ? "" : today, base: data.focus ? today : "", what: data.title })}
              >
                <Star fill={data.focus ? "currentColor" : "none"} aria-hidden="true" />
              </Button>
            </Tip>
          </div>
          <SheetDescription className="flex flex-wrap items-center gap-1.5">
            <Badge variant="outline" style={{ borderColor: data.color || undefined }}>
              {data.project_name || "No project"}
            </Badge>
            <Badge variant="outline">{data.kind}</Badge>
            {data.priority != null && <Badge variant="outline">Priority {data.priority}</Badge>}
            {data.deprioritized && <Badge variant="outline">Deprioritized</Badge>}
            {data.review && <Badge variant="outline">On review list</Badge>}
          </SheetDescription>
        </SheetHeader>
        <div className="px-4 pb-3">
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => setAction({ kind: "deadline", tasks: [data] })}>
              {data.deadline ? `Due ${data.deadline}` : "Set deadline"} <span className="ml-1 text-muted-foreground">(s)</span>
            </Button>
            <Button variant="outline" size="sm" onClick={() => setAction({ kind: "move", tasks: [data] })}>
              Move to project <span className="ml-1 text-muted-foreground">(m)</span>
            </Button>
            {data.status !== "archived" && (
              <Button variant="outline" size="sm" onClick={archive}>
                Archive <span className="ml-1 text-muted-foreground">(a)</span>
              </Button>
            )}
          </div>
        </div>
        </div>

        <div data-drawer-body onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 0)} className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-4 pb-4 pt-4">
          {data.links.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {data.links.map((l) => (
                <a key={l.url} href={l.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs hover:bg-accent">
                  {l.label} <ExternalLink className="size-3" aria-hidden="true" />
                </a>
              ))}
            </div>
          )}

          <DescriptionEditor
            raw={data.intro_raw}
            html={data.description_html}
            emptyText="No description yet."
            discardText="Your changes to the description are not saved."
            busy={describe.isPending}
            onSave={(body, done) => describe.mutate({ id: data.id, body }, { onSuccess: done })}
          />

          {data.queued.length > 0 && (
            <div>
              <h3 className="mb-1 text-sm font-semibold">Being written</h3>
              <ul className="flex flex-col gap-1">
                {data.queued.map((p) => (
                  <li key={p.intent_id} className="flex items-center justify-between gap-2 rounded-md bg-muted px-2 py-1 text-xs">
                    <span className="truncate">{p.desc}</span>
                    <Button variant="ghost" size="icon" className="size-6" aria-label={`Undo "${p.desc}"`} onClick={() => cancelIntent.mutate(p.intent_id)}>
                      <X className="size-3.5" aria-hidden="true" />
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <NoteBox key={data.id} draftKey={data.id} autoFocus busy={addNote.isPending} onAdd={(text, done) => addNote.mutate({ id: data.id, text }, { onSuccess: done })} />

          <div>
            <h3 className="mb-1 text-sm font-semibold">Log</h3>
            {data.log.length === 0 ? (
              <p className="text-sm text-muted-foreground">No log entries yet. Notes and changes show up here.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {data.log.map((entry, i) => (
                  <li key={i} className="text-sm">
                    <div className="mb-0.5 text-xs text-muted-foreground">
                      {entry.stamp} · {entry.origin_label}
                    </div>
                    <RichHtml className="md" html={entry.html} />
                  </li>
                ))}
              </ul>
            )}
          </div>

          {data.history.length > 0 && (
            <div>
              <h3 className="mb-1 text-sm font-semibold">History</h3>
              <ul className="flex flex-col gap-1 text-xs text-muted-foreground">
                {data.history.map((e, i) => (
                  <li key={i}>
                    <span title={absolute(e.ts)}>{relative(e.ts)}</span> — {e.summary || e.verb}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </SheetContent>
      <TaskActionDialog
        target={action}
        projects={projects}
        onClose={() => setAction(null)}
        onSetDeadline={(ids, value) => ids.forEach((id) => setField.mutate({ id, field: "deadline", value, base: id === data.id ? (data.deadline ?? "") : "", what: data.title }))}
        onMove={(ids, slug) => ids.forEach((id) => setField.mutate({ id, field: "project", value: slug, base: id === data.id ? data.project : "", what: data.title }))}
      />
    </Sheet>
  );
}
