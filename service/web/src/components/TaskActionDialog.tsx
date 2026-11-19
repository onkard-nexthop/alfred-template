import { useEffect, useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { parseWhen } from "@/lib/dates";
import { plural } from "@/lib/format";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

export type TaskAction = { kind: "deadline" | "move"; tasks: TaskSummary[] } | null;

/**
 * The dialog behind the `s` (deadline) and `m` (move to project) task keys. Acts on the
 * selected tasks when there is a selection, otherwise on the one task under the cursor.
 * One instance per page.
 */
export function TaskActionDialog({
  target,
  projects,
  onClose,
  onSetDeadline,
  onMove,
}: {
  target: TaskAction;
  projects: Record<string, string>;
  onClose: () => void;
  onSetDeadline: (ids: string[], iso: string) => void;
  onMove: (ids: string[], slug: string) => void;
}) {
  const id = useId();
  const [text, setText] = useState("");
  const [bad, setBad] = useState(false);

  useEffect(() => {
    if (target?.kind === "deadline") {
      setText(target.tasks.length === 1 ? (target.tasks[0].deadline ?? "") : "");
      setBad(false);
    }
  }, [target]);

  if (!target) return null;
  const { tasks, kind } = target;
  const ids = tasks.map((t) => t.id);
  const label = tasks.length === 1 ? tasks[0].title : plural(tasks.length, "task");

  if (kind === "deadline") {
    const submit = () => {
      const parsed = parseWhen(text, new Date());
      if (parsed === null) {
        setBad(true);
        return;
      }
      onSetDeadline(ids, parsed);
      onClose();
    };
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Set the deadline</DialogTitle>
            <DialogDescription className="truncate">{label}</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-2">
            <Label htmlFor={id}>Deadline</Label>
            <Input
              id={id}
              autoFocus
              placeholder="today, fri, next week, 2026-11-20…"
              value={text}
              aria-invalid={bad || undefined}
              aria-describedby={bad ? `${id}-err` : undefined}
              onChange={(e) => (setText(e.target.value), setBad(false))}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  submit();
                }
              }}
            />
            {bad && (
              <p id={`${id}-err`} className="text-xs text-destructive">
                Not a date. Try "today", "fri", "in 3 days" or 2026-11-20.
              </p>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => (onSetDeadline(ids, ""), onClose())}>
              Clear deadline
            </Button>
            <Button size="sm" onClick={submit}>
              Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Move to a project</DialogTitle>
          <DialogDescription className="truncate">{label}</DialogDescription>
        </DialogHeader>
        <Select
          defaultValue={tasks.length === 1 ? tasks[0].project : undefined}
          onValueChange={(slug) => {
            onMove(ids, slug);
            onClose();
          }}
        >
          <SelectTrigger autoFocus className="w-full">
            <SelectValue placeholder="Choose a project" />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(projects).map(([slug, name]) => (
              <SelectItem key={slug} value={slug}>
                {name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </DialogContent>
    </Dialog>
  );
}
