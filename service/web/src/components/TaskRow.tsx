import { Archive, CalendarClock, Check, Circle, Folder, Star } from "lucide-react";
import { Link } from "react-router";
import { Checkbox } from "@/components/ui/checkbox";
import { Tip } from "@/shell/Tip";
import { dayLabel } from "@/shell/dayLabel";
import { cn } from "@/lib/utils";
import { dueChip } from "@/lib/dates";
import { hueColor } from "@/lib/hue";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

const CHIP_CLS: Record<string, string> = {
  overdue: "bg-destructive-soft text-destructive",
  today: "bg-warning-soft text-warning",
  soon: "bg-warning-soft text-warning",
  week: "bg-muted text-muted-foreground",
  later: "bg-muted text-muted-foreground",
};

/** Shown on hover, on keyboard focus inside the row and on the cursor row. */
const SHOW = cn(
  "pointer-events-none flex items-center gap-2 opacity-0",
  "group-hover:pointer-events-auto group-hover:opacity-100 group-focus-within:pointer-events-auto group-focus-within:opacity-100",
  "group-data-[cursor=true]:pointer-events-auto group-data-[cursor=true]:opacity-100",
);

export function TaskRow({
  task,
  cursorProps,
  showProject,
  selecting,
  selected,
  onToggleSelect,
  onOpen,
  onToggleDone,
  onToggleFocus,
  onDeadline,
  onMove,
  onArchive,
}: {
  task: TaskSummary;
  cursorProps: { ref: (el: HTMLElement | null) => void; "data-cursor": boolean };
  showProject?: boolean;
  selecting: boolean;
  selected: boolean;
  onToggleSelect: () => void;
  onOpen: () => void;
  onToggleDone: () => void;
  onToggleFocus: () => void;
  onDeadline: () => void;
  onMove: () => void;
  onArchive: () => void;
}) {
  const chip = task.deadline ? dueChip(task.deadline, new Date()) : null;
  const done = task.status === "done";
  const hasChips = task.priority != null || chip != null;
  const actions = (
    <>
      {!task.focus && (
        <Tip label="Add to today (f)">
          <button type="button" onClick={onToggleFocus} aria-label={`Add "${task.title}" to today`} className="shrink-0">
            <Star className="size-4" aria-hidden="true" />
          </button>
        </Tip>
      )}
      <Tip label="Set deadline (s)">
        <button
          type="button"
          onClick={onDeadline}
          aria-label={`Set a deadline for "${task.title}"`}
          className="shrink-0 text-muted-foreground hover:text-foreground"
        >
          <CalendarClock className="size-4" aria-hidden="true" />
        </button>
      </Tip>
      <Tip label="Move to project (m)">
        <button
          type="button"
          onClick={onMove}
          aria-label={`Move "${task.title}" to another project`}
          className="shrink-0 text-muted-foreground hover:text-foreground"
        >
          <Folder className="size-4" aria-hidden="true" />
        </button>
      </Tip>
      <Tip label="Archive (a)">
        <button
          type="button"
          onClick={onArchive}
          aria-label="Archive"
          className="shrink-0 text-muted-foreground hover:text-foreground"
        >
          <Archive className="size-4" aria-hidden="true" />
        </button>
      </Tip>
    </>
  );
  return (
    <div
      {...cursorProps}
      role="listitem"
      tabIndex={-1}
      className={cn(
        "group relative flex min-h-8 items-center gap-2 rounded-md px-2 text-dense outline-none",
        "focus:bg-accent data-[cursor=true]:bg-accent",
      )}
    >
      {selecting && (
        <Checkbox checked={selected} onCheckedChange={onToggleSelect} aria-label={`Select "${task.title}"`} />
      )}
      <Tip label={done ? "Mark not done" : "Mark done"}>
        <button
          type="button"
          onClick={onToggleDone}
          aria-label={done ? `Mark "${task.title}" not done` : `Mark "${task.title}" done`}
          className={cn(
            "flex size-5 shrink-0 items-center justify-center rounded-full border coarse:size-9",
            done ? "border-success bg-success text-success-foreground" : "border-input text-transparent hover:text-muted-foreground",
          )}
        >
          {done ? <Check className="size-3" aria-hidden="true" /> : <Circle className="size-3" aria-hidden="true" />}
        </button>
      </Tip>
      <Link to={`/tasks/${task.id}`} onClick={(e) => (e.preventDefault(), onOpen())} className={cn("min-w-0 flex-1 truncate", done && "text-muted-foreground line-through")}>
        {task.title}
      </Link>
      {task.pending && (
        <Tip label="Saving…">
          <span className="size-1.5 shrink-0 rounded-full bg-muted-foreground" aria-hidden="true" />
        </Tip>
      )}
      {showProject && task.project && (
        <Tip label={task.project_name}>
          <span className="hidden w-40 shrink-0 items-center gap-1 text-xs text-muted-foreground sm:inline-flex">
            <span className="inline-block size-1.5 shrink-0 rounded-full" style={{ backgroundColor: hueColor(task.color) }} aria-hidden="true" />
            <span className="truncate">{task.project_name}</span>
          </span>
        </Tip>
      )}
      {/* Chips and hover actions share one grid cell, so the actions take the chips' place and never
          sit over text. A row without chips reserves nothing at rest (zero width, and a negative
          margin cancels the flex gap). On hover the cell opens and the title truncates before it.
          A starred task keeps its star in place, so the star is not in the actions. */}
      <div
        className={cn(
          "grid shrink-0 items-center justify-items-end",
          !hasChips && "-ml-2 max-w-0 overflow-hidden",
          !hasChips && "group-hover:ml-0 group-hover:max-w-24 group-focus-within:ml-0 group-focus-within:max-w-24 group-data-[cursor=true]:ml-0 group-data-[cursor=true]:max-w-24",
        )}
      >
        {hasChips && (
          <div className="col-start-1 row-start-1 flex items-center gap-2 group-hover:opacity-0 group-focus-within:opacity-0 group-data-[cursor=true]:opacity-0">
            {task.priority != null && (
              <Tip label={`Priority ${task.priority}`}>
                <span className="shrink-0 rounded-full bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">
                  {task.priority}
                </span>
              </Tip>
            )}
            {chip && (
              chip.cls === "overdue" ? (
                <Tip label={`Overdue: was due ${dayLabel(task.deadline)}`}>
                  <span className={cn("shrink-0 rounded-full px-1.5 py-0.5 text-xs tabular-nums", CHIP_CLS[chip.cls])}>{chip.label}</span>
                </Tip>
              ) : (
                <span className={cn("shrink-0 rounded-full px-1.5 py-0.5 text-xs tabular-nums", CHIP_CLS[chip.cls])}>{chip.label}</span>
              )
            )}
          </div>
        )}
        <div data-actions className={cn(SHOW, "col-start-1 row-start-1")}>
          {actions}
        </div>
      </div>
      {task.focus && (
        <Tip label="Marked for today">
          <button
            type="button"
            onClick={onToggleFocus}
            aria-label={`Remove "${task.title}" from today`}
            className="shrink-0 text-brand"
            data-cursor={cursorProps["data-cursor"]}
          >
            <Star className="size-4" fill="currentColor" aria-hidden="true" />
          </button>
        </Tip>
      )}
    </div>
  );
}
