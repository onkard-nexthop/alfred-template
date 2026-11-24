import { useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useNewTask } from "@/hooks/useTaskActions";
import { iso } from "@/lib/dates";
import { parseQuick } from "@/lib/quickadd";
import { cn } from "@/lib/utils";

/**
 * The `n` quick-add box: a title plus the mini syntax (#project, !N, ^date, +today/+read/+review).
 * See docs/shortcuts.md and agent.ts's glossary.
 */
export function QuickAdd({
  open,
  onOpenChange,
  projects,
  defaultProject,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projects: Record<string, string>;
  /** A project slug for a page that belongs to one project. A `#project` in the text still wins. */
  defaultProject?: string;
}) {
  const [text, setText] = useState("");
  const newTask = useNewTask();
  const today = new Date();
  const parsed = parseQuick(text, today, projects);

  const submit = () => {
    if (!parsed.title.trim()) return;
    newTask.mutate(
      {
        title: parsed.title.trim(),
        project: parsed.project || defaultProject || "",
        deadline: parsed.deadline,
        priority: parsed.priority,
        focus_today: parsed.focus ? iso(today) : "",
        kind: parsed.kind || "task",
        body: "",
      },
      { onSuccess: () => (setText(""), onOpenChange(false)) },
    );
  };

  return (
    <Dialog open={open} onOpenChange={(o) => (onOpenChange(o), !o && setText(""))}>
      <DialogContent className="sm:max-w-md" onCloseAutoFocus={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>New task</DialogTitle>
          <DialogDescription>
            Use <code className="font-mono">#project</code>, <code className="font-mono">!2</code> for priority,{" "}
            <code className="font-mono">^fri</code> for a deadline, and <code className="font-mono">+today</code>, <code className="font-mono">+read</code> or{" "}
            <code className="font-mono">+review</code>.
          </DialogDescription>
        </DialogHeader>
        <Input
          autoFocus
          placeholder="Fix the login bug #work !1 ^fri +today"
          value={text}
          disabled={newTask.isPending}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              submit();
            }
          }}
        />
        {defaultProject && !parsed.project && (
          <p className="text-xs text-muted-foreground">In {projects[defaultProject] ?? defaultProject}.</p>
        )}
        {parsed.chips.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {parsed.chips.map((c, i) => (
              <span
                key={i}
                className={cn("rounded-full px-2 py-0.5 text-xs", c.bad ? "bg-destructive-soft text-destructive" : "bg-muted text-muted-foreground")}
              >
                {c.text}
              </span>
            ))}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
