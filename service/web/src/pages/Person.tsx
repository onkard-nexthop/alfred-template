import { Alert, AlertDescription } from "@/components/ui/alert";
import { isNotFound } from "@/api/api";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { usePerson, useProjects } from "@/api/queries";
import { RichHtml } from "@/components/RichHtml";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { SIDE_CAP, SideList } from "@/components/SideList";
import { MiniTaskList } from "@/components/MiniTaskList";
import { TaskKeyOverlays } from "@/components/TaskKeyOverlays";
import { usePersonNote } from "@/hooks/useTaskActions";
import { useTaskKeys } from "@/hooks/useTaskKeys";
import { iso } from "@/lib/dates";
import { Composer } from "@/shell/Composer";
import { DataGuard } from "@/shell/DataGuard";
import { BackLink } from "@/shell/BackLink";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";

export default function Person() {
  const { slug = "" } = useParams();
  return (
    <DataGuard what="this person">
      <PersonPage slug={slug} />
    </DataGuard>
  );
}

function PersonPage({ slug }: { slug: string }) {
  const { data, error, refetch, isLoading, isFetching } = usePerson(slug);
  const { data: projectRows } = useProjects();
  const projects = Object.fromEntries((projectRows ?? []).map((p) => [p.slug, p.name]));
  const today = iso(new Date());
  const [sideAll, setSideAll] = useState(false);
  const side = data?.side ?? [];
  const sideShown = sideAll ? side : side.slice(0, SIDE_CAP);
  const tasks = [...(data?.tasks ?? []), ...sideShown];
  const keys = useTaskKeys(tasks, today);

  const meta = data ? [data.role, data.org, data.slack_id ? `Slack ${data.slack_id}` : ""].filter(Boolean) : [];

  const header = (
    <>
      <BackLink to="/people" label="People" />
      <PageHeader
        title={
          data && (
            <span className="flex items-center gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-sm font-semibold">
                {initials(data.name)}
              </span>
              {data.name}
            </span>
          )
        }
        description={meta.length ? meta.join(" · ") : "Notes on this person and the tasks that name them."}
      />
    </>
  );

  if (isNotFound(error) && !data) {
    return (
      <div className="flex flex-col">
        {header}
        <EmptyState
          title="Person not found"
          action={
            <Button asChild variant="outline" size="sm">
              <Link to="/people">Back to People</Link>
            </Button>
          }
        >
          No one has this address.
        </EmptyState>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="flex flex-col">
        {header}
        <QueryError what="this person" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div className="flex flex-col">
        {header}
        <RowsSkeleton className="max-w-240" rowClassName="h-24" />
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
          {data.html && <RichHtml as="article" className="md max-w-240" html={data.html} />}
        </div>
        <aside className="flex min-w-0 flex-col gap-6">
          <section>
            <h2 className="mb-2 text-base font-semibold">Add a note</h2>
            <PersonNoteComposer slug={data.slug} />
          </section>
          {data.tasks.length > 0 && (
            <section>
              <h2 className="mb-2 text-base font-semibold">
                Tasks that name them{" "}
                <span className="font-normal text-muted-foreground tabular-nums">{data.tasks.length}</span>
              </h2>
              <MiniTaskList tasks={data.tasks} empty="None" keys={keys} label="Tasks that name them" />
            </section>
          )}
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
        </aside>
      </div>
      <TaskKeyOverlays keys={keys} tasks={tasks} today={today} projects={projects} />
    </div>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase();
}

function PersonNoteComposer({ slug }: { slug: string }) {
  const [text, setText] = useState("");
  const note = usePersonNote();
  return (
    <Composer
      label="Note"
      value={text}
      onChange={setText}
      onSubmit={() => note.mutate({ slug, text }, { onSuccess: () => setText("") })}
      submitLabel="Add note"
      placeholder="What changed, with the date context"
      busy={note.isPending}
      blocked={!text.trim()}
      whyOff={!text.trim() ? "Write something to add." : undefined}
    />
  );
}
