import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { useProjects } from "@/api/queries";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CardsSkeleton } from "@/components/RowsSkeleton";
import { Textarea } from "@/components/ui/textarea";
import { hueColor } from "@/lib/hue";
import { useNewProject } from "@/hooks/useTaskActions";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { Tip } from "@/shell/Tip";
import { useHotkeys } from "@/shell/useHotkeys";
import { useListCursor } from "@/shell/useListCursor";

export default function Projects() {
  return (
    <DataGuard what="projects">
      <ProjectsPage />
    </DataGuard>
  );
}

function ProjectsPage() {
  const { data, error, refetch, isLoading, isFetching } = useProjects();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const active = data?.filter((p) => p.status === "active") ?? [];
  const other = data?.filter((p) => p.status !== "active") ?? [];
  const [otherOpen, setOtherOpen] = useState(false);
  // The cursor walks the active projects, then the archived and paused ones.
  const everyone = [...active, ...other];
  const cursor = useListCursor(everyone.length, (i) => void navigate(`/projects/${everyone[i].slug}`));
  // The archived and paused cards sit in a closed <details>. A cursor that lands on one opens it.
  useEffect(() => {
    if (cursor.index >= active.length) setOtherOpen(true);
  }, [cursor.index, active.length]);
  useHotkeys([{ keys: "n", run: () => setOpen(true) }]);

  const header = (
    <PageHeader
      description="Projects group your tasks and carry their own notes."
      actions={
        <Tip label="New project (n)">
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus aria-hidden="true" />
            New project
          </Button>
        </Tip>
      }
    />
  );

  if (error && !data) {
    return (
      <div>
        {header}
        <QueryError what="projects" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div>
        {header}
        <CardsSkeleton />
      </div>
    );
  }

  return (
    <div>
      {header}
      {data.length === 0 ? (
        <EmptyState title="No projects yet" action={<Button size="sm" onClick={() => setOpen(true)}>New project</Button>}>
          Projects group your tasks.
        </EmptyState>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3" data-list>
            {active.map((p, i) => (
              <Link
                key={p.slug}
                {...cursor.itemProps(i)}
                to={`/projects/${p.slug}`}
                data-id={p.slug}
                data-title={p.name}
                className="flex flex-col gap-2 rounded-xl border bg-card p-4 shadow-xs outline-none hover:border-ring/50"
              >
                <div className="flex items-center gap-2">
                  <span className="size-2.5 shrink-0 rounded-full bg-primary" style={{ backgroundColor: hueColor(p.color) }} aria-hidden="true" />
                  <span className="truncate font-semibold">{p.name}</span>
                </div>
                <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  <div className="flex gap-1">
                    <Stat label="open" value={p.stats.open} />
                    {p.stats.side > 0 && (
                      <span>
                        {p.stats.open > 0 ? "· " : ""}
                        {p.stats.side} to review/read
                      </span>
                    )}
                  </div>
                  <Stat label="in focus" value={p.stats.focus} />
                  <Stat label="overdue" value={p.stats.overdue} />
                </div>
              </Link>
            ))}
          </div>
          {other.length > 0 && (
            <details className="mt-4" open={otherOpen} onToggle={(e) => setOtherOpen(e.currentTarget.open)}>
              <summary className="cursor-pointer text-sm text-muted-foreground">
                {other.length} archived or paused
              </summary>
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {other.map((p, i) => (
                  <Link
                    key={p.slug}
                    {...cursor.itemProps(active.length + i)}
                    to={`/projects/${p.slug}`}
                    data-id={p.slug}
                    data-title={p.name}
                    className="flex items-center gap-2 rounded-xl border bg-card p-4 opacity-70 shadow-xs outline-none hover:opacity-100 data-[cursor=true]:opacity-100"
                  >
                    <span className="truncate font-medium">{p.name}</span>
                    <span className="ml-auto text-xs text-muted-foreground">{p.status}</span>
                  </Link>
                ))}
              </div>
            </details>
          )}
        </>
      )}
      <NewProjectDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  if (!value) return null;
  return (
    <div>
      <span className="font-medium tabular-nums text-foreground">{value}</span> {label}
    </div>
  );
}

function NewProjectDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const [name, setName] = useState("");
  const [objectives, setObjectives] = useState("");
  const create = useNewProject();

  const submit = () => {
    if (!name.trim()) return;
    create.mutate(
      { name: name.trim(), objectives, description: "" },
      {
        onSuccess: () => {
          setName("");
          setObjectives("");
          onOpenChange(false);
        },
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New project</DialogTitle>
          <DialogDescription>Projects group your tasks and carry their own notes page.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="proj-name">Name</Label>
            <Input id="proj-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoFocus />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="proj-obj">Objectives</Label>
            <Textarea
              id="proj-obj"
              value={objectives}
              onChange={(e) => setObjectives(e.target.value)}
              placeholder="One per line"
              rows={3}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  submit();
                }
              }}
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button disabled={!name.trim() || create.isPending} onClick={submit}>
            Create
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
