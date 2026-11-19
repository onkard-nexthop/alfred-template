import { Plus } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { isNotFound } from "@/api/api";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { useProject, useProjects } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { RichHtml } from "@/components/RichHtml";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { SIDE_CAP, SideList } from "@/components/SideList";
import { MiniTaskList } from "@/components/MiniTaskList";
import { ToneBadge } from "@/components/ToneBadge";
import { TaskKeyOverlays } from "@/components/TaskKeyOverlays";
import { useProjectNote } from "@/hooks/useTaskActions";
import { useTaskKeys } from "@/hooks/useTaskKeys";
import { iso } from "@/lib/dates";
import { hueColor } from "@/lib/hue";
import { Composer } from "@/shell/Composer";
import { DataGuard } from "@/shell/DataGuard";
import { BackLink } from "@/shell/BackLink";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";

export default function Project() {
  const { slug = "" } = useParams();
  return (
    <DataGuard what="the project">
      <ProjectPage slug={slug} />
    </DataGuard>
  );
}

function ProjectPage({ slug }: { slug: string }) {
  const { data, error, refetch, isLoading, isFetching } = useProject(slug);
  const { data: projectRows } = useProjects();
  const projects = Object.fromEntries((projectRows ?? []).map((p) => [p.slug, p.name]));
  const today = iso(new Date());
  const [sideAll, setSideAll] = useState(false);
  const side = data?.side ?? [];
  const sideShown = sideAll ? side : side.slice(0, SIDE_CAP);
  const tasks = [...(data?.tasks ?? []), ...sideShown];
  const keys = useTaskKeys(tasks, today);

  const header = (
    <>
      <BackLink to="/projects" label="Projects" />
      <PageHeader
        title={
          data && (
            <span className="flex items-center gap-2">
              <span className="size-2.5 shrink-0 rounded-full bg-primary" style={{ backgroundColor: hueColor(data.color) }} aria-hidden="true" />
              {data.name}
              {data.status !== "active" && <ToneBadge tone="warning">{data.status}</ToneBadge>}
            </span>
          )
        }
        description={
          data
            ? `${data.tasks.length} open ${data.tasks.length === 1 ? "task" : "tasks"} and the notes kept on this project.`
            : "This project's open tasks and notes."
        }
      />
    </>
  );

  if (isNotFound(error) && !data) {
    return (
      <div className="flex flex-col">
        {header}
        <EmptyState
          title="Project not found"
          action={
            <Button asChild variant="outline" size="sm">
              <Link to="/projects">Back to Projects</Link>
            </Button>
          }
        >
          No project has this address.
        </EmptyState>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="flex flex-col">
        {header}
        <QueryError what="the project" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div className="flex flex-col">
        {header}
        <RowsSkeleton className="max-w-240" />
      </div>
    );
  }

  return (
    <div className="flex flex-col">
      {header}
      {data.error && (
        <Alert variant="destructive" className="mb-4">
          <AlertDescription>The frontmatter did not parse: {data.error}</AlertDescription>
        </Alert>
      )}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex flex-col gap-6">
          <section>
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-base font-semibold">
                Open tasks{" "}
                <span className="font-normal text-muted-foreground tabular-nums">{data.tasks.length}</span>
              </h2>
              <span className="flex-1" />
              <Button variant="outline" size="sm" onClick={() => keys.setQuickAdd(true)}>
                <Plus aria-hidden="true" />
                New task
              </Button>
            </div>
            <MiniTaskList tasks={data.tasks} empty="Nothing open in this project." keys={keys} label="Open tasks" />
          </section>
          {side.length > 0 && (
            <SideList
              title="Reviews and reading"
              tasks={sideShown}
              total={side.length}
              expanded={sideAll}
              onToggle={() => setSideAll(!sideAll)}
              keys={keys}
              start={data.tasks.length}
              showCount
              headingClassName="mb-2"
            />
          )}
          {data.html && <RichHtml as="section" className="md max-w-240" html={data.html} />}
        </div>
        <aside className="min-w-0">
          <h2 className="mb-2 text-base font-semibold">Add a note</h2>
          <ProjectNoteComposer slug={data.slug} />
        </aside>
      </div>
      <TaskKeyOverlays keys={keys} tasks={tasks} today={today} projects={projects} defaultProject={data.slug} />
    </div>
  );
}

function ProjectNoteComposer({ slug }: { slug: string }) {
  const [text, setText] = useState("");
  const note = useProjectNote();
  return (
    <Composer
      label="Note"
      value={text}
      onChange={setText}
      onSubmit={() => note.mutate({ slug, text }, { onSuccess: () => setText("") })}
      submitLabel="Add note"
      placeholder="A decision, a date, a change of scope"
      busy={note.isPending}
      blocked={!text.trim()}
      whyOff={!text.trim() ? "Write something to add." : undefined}
    />
  );
}
