import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { useHotkeys } from "@/shell/useHotkeys";
import { useCursorFollowsId } from "./useCursorFollowsId";
import { useListCursor, type ListCursor } from "@/shell/useListCursor";
import { taskWhat, useArchive, useBulkField, useSetField } from "./useTaskActions";
import type { TaskAction } from "@/components/TaskActionDialog";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

/**
 * The task keys shared by every page with a task list: Today and Board.
 * `d` done, `f` focus, `s` deadline, `m` move, `e`/enter/o open, `x` select, Esc clears the selection first and the cursor second,
 * `[`/`]` move the drawer to the previous or next task (read by Task.tsx from router state).
 * `a` archives. `s`, `m` and `a` act on the current selection when there is one, else on the cursor row.
 *
 * `today` is the server's "today" (an ISO date), because `focus_today` is a date field, not a
 * flag: turning focus on sets it to today, off clears it. The bulk write omits `base` and lets
 * the service read the file's current value, so no base needs guessing here.
 */
export function useTaskKeys(tasks: TaskSummary[], today: string) {
  const navigate = useNavigate();
  const location = useLocation();
  const setField = useSetField();
  const bulkField = useBulkField();
  const archiver = useArchive();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [action, setAction] = useState<TaskAction>(null);
  const [quickAdd, setQuickAdd] = useState(false);
  const [tellAlfred, setTellAlfred] = useState(false);

  const ids = useMemo(() => tasks.map((t) => t.id), [tasks]);
  /** Opens a row as a drawer over this page. Shared by the hotkey path (Enter/o/e) and a row click. */
  const open = (i: number) => {
    const task = tasks[i];
    if (task) void navigate(`/tasks/${task.id}`, { state: { ids, background: location } });
  };
  // Esc binds before the cursor's own Esc, because the first binding for a key wins. With a
  // selection it clears the selection. With none it clears the cursor and leaves the key alone.
  const cursorRef = useRef<ListCursor | null>(null);
  useHotkeys([
    {
      keys: "escape",
      run: () => {
        if (selected.size > 0) return void setSelected(new Set());
        cursorRef.current?.setIndex(-1);
        return false;
      },
    },
  ]);
  const cursor = useListCursor(tasks.length, open);
  cursorRef.current = cursor;
  const refocusTimer = useRef<number | undefined>(undefined);

  // After the drawer closes, Task.tsx sends us back here with the id of the task that was open,
  // so the keyboard cursor lands back on it. Clear the state once used, so a refresh doesn't repeat it.
  useEffect(() => {
    const restoreId = (location.state as { restoreCursorId?: string } | null)?.restoreCursorId;
    if (!restoreId) return;
    const idx = tasks.findIndex((t) => t.id === restoreId);
    if (idx >= 0) {
      cursor.setIndex(idx);
      // The cursor index may not change (the next task slid into the closed task's row), and the
      // drawer's close can leave focus on the page body. Put focus on the cursor row once it settles.
      // The timer lives in a ref, so the unmount effect below can clear it. This effect re-runs when
      // it clears `location.state`, so its own cleanup must not cancel the timer.
      refocusTimer.current = window.setTimeout(
        () => document.querySelector<HTMLElement>('[data-cursor="true"]')?.focus({ preventScroll: true }),
        60,
      );
    }
    void navigate(`${location.pathname}${location.search}`, { replace: true, state: null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.state]);

  // A late refocus after unmount (or after a test ends) must not run.
  useEffect(
    () => () => {
      if (refocusTimer.current !== undefined) window.clearTimeout(refocusTimer.current);
    },
    [],
  );

  // A refetch can reorder or grow the list. The cursor stays on the same task.
  useCursorFollowsId(cursor, ids);

  const current = (): TaskSummary | undefined => (cursor.index >= 0 ? tasks[cursor.index] : undefined);
  const selectedTasks = tasks.filter((t) => selected.has(t.id));
  /** The tasks `s`/`m`/bulk buttons act on: the selection if there is one, else the cursor row. */
  const targetTasks = (): TaskSummary[] => (selectedTasks.length > 0 ? selectedTasks : current() ? [current()!] : []);

  const toggleDone = (task: TaskSummary) =>
    setField.mutate({ id: task.id, field: "status", value: task.status === "done" ? "open" : "done", base: task.status, what: task.title });
  const toggleFocus = (task: TaskSummary) =>
    setField.mutate({ id: task.id, field: "focus_today", value: task.focus ? "" : today, base: task.focus ? today : "", what: task.title });
  const toggleSelect = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  /** Archive tasks and clear the selection. The toast offers Undo. */
  const archive = (ts: TaskSummary[]) => {
    if (ts.length === 0) return;
    archiver.archive(ts.map((t) => t.id), taskWhat(ts));
    setSelected(new Set());
  };

  useHotkeys([
    { keys: "n", run: () => (setQuickAdd(true), undefined) },
    { keys: "t", run: () => (setTellAlfred(true), undefined) },
    {
      keys: "d",
      run: () => {
        const t = current();
        if (t) toggleDone(t);
      },
    },
    {
      keys: "f",
      run: () => {
        const t = current();
        if (t) toggleFocus(t);
      },
    },
    {
      keys: "s",
      run: () => {
        const ts = targetTasks();
        if (ts.length) setAction({ kind: "deadline", tasks: ts });
      },
    },
    {
      keys: "m",
      run: () => {
        const ts = targetTasks();
        if (ts.length) setAction({ kind: "move", tasks: ts });
      },
    },
    {
      keys: "a",
      run: () => archive(targetTasks()),
    },
    {
      keys: "e",
      run: () => {
        if (cursor.index >= 0) open(cursor.index);
      },
    },
    {
      keys: "x",
      run: () => {
        const t = current();
        if (t) toggleSelect(t.id);
      },
    },
  ]);

  /** Set one field on every selected task at once, e.g. "add to today" from the bulk bar. */
  const whatFor = (ids: string[]) => taskWhat(tasks.filter((t) => ids.includes(t.id)));
  const bulk = (field: "status" | "focus_today" | "deprioritized", value: string) => {
    if (selectedTasks.length === 0) return;
    bulkField.mutate({ ids: selectedTasks.map((t) => t.id), field, value, bases: {}, what: taskWhat(selectedTasks) });
    setSelected(new Set());
  };

  return {
    cursor,
    open,
    selected,
    selecting: selected.size > 0,
    toggleSelect,
    clearSelection: () => setSelected(new Set()),
    bulk,
    action,
    setAction,
    setDeadline: (ids: string[], value: string) => bulkField.mutate({ ids, field: "deadline", value, bases: {}, what: whatFor(ids) }),
    move: (ids: string[], slug: string) => bulkField.mutate({ ids, field: "project", value: slug, bases: {}, what: whatFor(ids) }),
    toggleDone,
    toggleFocus,
    archive,
    archiveSelected: () => archive(selectedTasks),
    quickAdd,
    setQuickAdd,
    tellAlfred,
    setTellAlfred,
  };
}
