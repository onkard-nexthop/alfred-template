import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { dayLabel } from "@/shell/dayLabel";
import type { useTaskKeys } from "@/hooks/useTaskKeys";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

/** Rows a side list shows before "Show all". */
export const SIDE_CAP = 8;

/** "Nov 9": the month and day, with no weekday or year. */
function shortDate(iso: string | null | undefined): string {
  const d = iso ? new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? `${iso}T00:00:00` : iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "";
}

/** A compact side list of reading or review tasks: title, then the deadline or the age. The rows share the page's cursor and keys. */
export function SideList({
  title,
  tasks,
  total,
  expanded,
  onToggle,
  keys,
  start,
  showCount,
  headingClassName = "mb-1 px-2",
}: {
  title: string;
  tasks: TaskSummary[];
  total: number;
  expanded: boolean;
  onToggle: () => void;
  keys: ReturnType<typeof useTaskKeys>;
  start: number;
  /** Put the number of tasks after the title. */
  showCount?: boolean;
  headingClassName?: string;
}) {
  return (
    <section>
      <h2 className={`${headingClassName} text-base font-semibold`}>
        {title}
        {showCount && (
          <>
            {" "}
            <span className="font-normal text-muted-foreground tabular-nums">{total}</span>
          </>
        )}
      </h2>
      <ul aria-label={title} className="flex flex-col">
        {tasks.map((t, i) => (
          <li
            key={t.id}
            {...keys.cursor.itemProps(start + i)}
            tabIndex={-1}
            className="flex items-start gap-2 rounded-md px-2 py-1 text-sm outline-none hover:bg-accent focus:bg-accent data-[cursor=true]:bg-accent"
          >
            <Link
              to={`/tasks/${t.id}`}
              onClick={(e) => (e.preventDefault(), keys.open(start + i))}
              className="line-clamp-2 min-w-0 flex-1"
            >
              {t.title}
            </Link>
            {(t.deadline || t.created) && (
              <span
                className="w-12 shrink-0 text-right text-xs tabular-nums text-muted-foreground"
                title={t.deadline ? `Due ${dayLabel(t.deadline)}` : `Added ${dayLabel(t.created)}`}
              >
                {shortDate(t.deadline ?? t.created)}
              </span>
            )}
          </li>
        ))}
      </ul>
      {total > SIDE_CAP && (
        <Button variant="ghost" size="sm" className="mt-1 text-muted-foreground" onClick={onToggle}>
          {expanded ? "Show fewer" : `Show all ${total}`}
        </Button>
      )}
    </section>
  );
}
