import { isNotFound } from "@/api/api";
import { Link, useNavigate, useParams } from "react-router";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useLogDay } from "@/api/queries";
import { DescriptionEditor } from "@/components/DescriptionEditor";
import { NoteBox } from "@/components/NoteBox";
import { Button } from "@/components/ui/button";
import { useDayNote, useDescribeDay } from "@/hooks/useDayActions";
import { RichHtml } from "@/components/RichHtml";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { ToneBadge, type Tone } from "@/components/ToneBadge";
import { eventLine } from "@/lib/feed";
import { statusLabel } from "@/lib/format";
import { DataGuard } from "@/shell/DataGuard";
import { dayLabel } from "@/shell/dayLabel";
import { BackLink } from "@/shell/BackLink";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { Tip } from "@/shell/Tip";
import { useHotkeys } from "@/shell/useHotkeys";

const STATUS_TONE: Record<string, Tone> = {
  approved: "success",
  "auto-approved": "success",
  draft: "warning",
};

export default function LogDay() {
  const { date = "" } = useParams();
  return (
    <DataGuard what="this day">
      <LogDayPage date={date} />
    </DataGuard>
  );
}

function LogDayPage({ date }: { date: string }) {
  const { data, error, refetch, isLoading, isFetching } = useLogDay(date);
  const navigate = useNavigate();
  const describe = useDescribeDay();
  const addNote = useDayNote();
  useHotkeys([
    { keys: "[", run: () => void (data?.older && navigate(`/log/${data.older}`)) },
    { keys: "]", run: () => void (data?.newer && navigate(`/log/${data.newer}`)) },
  ]);

  const header = (
    <>
      <BackLink to="/log" label="Log" />
      <PageHeader
        description="The journal entry, activity report and every recorded change for this day."
        title={
          data && (
            <Tip label={data.date}>
              <span>{dayLabel(data.date)}</span>
            </Tip>
          )
        }
        actions={
          data && (
            <>
              {data.older && (
                <Button asChild variant="outline" size="sm">
                  <Link to={`/log/${data.older}`} title={`Older: ${data.older}`}>
                    <ChevronLeft aria-hidden="true" /> Older
                  </Link>
                </Button>
              )}
              {data.newer && (
                <Button asChild variant="outline" size="sm">
                  <Link to={`/log/${data.newer}`} title={`Newer: ${data.newer}`}>
                    Newer <ChevronRight aria-hidden="true" />
                  </Link>
                </Button>
              )}
            </>
          )
        }
      />
    </>
  );

  if (isNotFound(error) && !data) {
    return (
      <div className="flex max-w-240 flex-col">
        {header}
        <EmptyState
          title="Day not found"
          action={
            <Button asChild variant="outline" size="sm">
              <Link to="/log">Back to Log</Link>
            </Button>
          }
        >
          Nothing is recorded under this date.
        </EmptyState>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="flex max-w-240 flex-col">
        {header}
        <QueryError what="this day" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div className="flex max-w-240 flex-col">
        {header}
        <RowsSkeleton rowClassName="h-24" />
      </div>
    );
  }

  return (
    <div className="flex max-w-240 flex-col">
      {header}
      <div className={`grid grid-cols-1 gap-6 ${data.events.length > 0 ? "lg:grid-cols-[minmax(0,1fr)_20rem]" : ""}`}>
        <div className="flex min-w-0 flex-col gap-6">
          {data.report && (
            <div className="rounded-xl border bg-card p-4 shadow-xs">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <strong className="text-sm">Activity report</strong>
                <ToneBadge tone={STATUS_TONE[data.report.status_kind] ?? "neutral"} className="max-w-60 truncate" title={data.report.status_label}>
                  {statusLabel(data.report.status_kind, data.report.status_label)}
                </ToneBadge>
                {data.report.draft && <span className="text-xs text-muted-foreground">Approved as is next morning unless you change it</span>}
              </div>
              <DescriptionEditor
                heading=""
                raw={data.report.source}
                html={data.report.html}
                emptyText="Nothing in this report."
                htmlClassName="md"
                escCancels
                fieldClassName="min-h-96 font-mono text-xs"
                hint={data.report.draft ? "Draft: saved edits replace the text." : "Approved: saved edits replace the text and are committed."}
                busy={describe.isPending}
                onSave={(body, done) => describe.mutate({ date: data.date, body }, { onSuccess: done })}
              />
              {data.report.references && (
                <details className="mt-3">
                  <summary className="cursor-pointer text-sm text-muted-foreground">References</summary>
                  <RichHtml className="md mt-2" html={data.report.references} />
                </details>
              )}
            </div>
          )}
          {data.journal_html && (
            <section>
              <h2 className="mb-2 text-base font-semibold">Journal</h2>
              <RichHtml as="article" className="md" html={data.journal_html} />
            </section>
          )}
          <NoteBox section busy={addNote.isPending} onAdd={(text, done) => addNote.mutate({ date: data.date, text }, { onSuccess: done })} />
          {!data.report && !data.journal_html && <p className="text-sm text-muted-foreground">Only recorded changes for this day.</p>}
        </div>
        {data.events.length > 0 && (
          <aside className="min-w-0">
            <h2 className="mb-2 text-base font-semibold">
              Changes{" "}
              <span className="font-normal text-muted-foreground tabular-nums">{data.events.length}</span>
            </h2>
            <ul className="flex flex-col gap-2">
              {data.events.map((e, i) => (
                <li key={i} className="text-sm break-words">
                  <span className="text-muted-foreground tabular-nums" title={e.ts}>
                    {e.ts.slice(11, 16)}
                  </span>{" "}
                  {e.link ? (
                    <Link to={e.link} className="underline underline-offset-2 hover:text-foreground">
                      {eventLine(e)}
                    </Link>
                  ) : (
                    eventLine(e)
                  )}
                </li>
              ))}
            </ul>
          </aside>
        )}
      </div>
    </div>
  );
}
