import { Link, useNavigate } from "react-router";
import { useLog } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { ToneBadge, type Tone } from "@/components/ToneBadge";
import { eventLine } from "@/lib/feed";
import { relative, statusLabel } from "@/lib/format";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { useListCursor } from "@/shell/useListCursor";

const STATUS_TONE: Record<string, Tone> = {
  approved: "success",
  "auto-approved": "success",
  draft: "warning",
};

export default function Log() {
  return (
    <DataGuard what="the log">
      <LogPage />
    </DataGuard>
  );
}

function LogPage() {
  const { data, error, refetch, isLoading, isFetching } = useLog();
  const navigate = useNavigate();
  const days = data?.days ?? [];
  const cursor = useListCursor(days.length, (i) => void navigate(`/log/${days[i].date}`));

  const header = (
    <PageHeader
      description="Journal entries, activity reports and every recorded change, by day."
      actions={
        <Button asChild variant="outline" size="sm">
          <Link to="/history">Commits</Link>
        </Button>
      }
    />
  );

  if (error && !data) {
    return (
      <div>
        {header}
        <QueryError what="the log" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div>
        {header}
        <RowsSkeleton />
      </div>
    );
  }

  let lastMonth = "";

  return (
    <div>
      {header}
      {days.length === 0 ? (
        <EmptyState title="No entries yet">Journal entries, reports and every change land here.</EmptyState>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <ul className="flex min-w-0 flex-col self-start overflow-hidden rounded-xl border bg-card shadow-xs" data-list>
            {days.map((d, i) => {
              const month = d.date.slice(0, 7);
              const showMonth = month !== lastMonth;
              lastMonth = month;
              return (
                <li key={d.date} className="border-b last:border-b-0">
                  {showMonth && (
                    <div className="px-3 pt-3 pb-1 text-[13px] font-semibold text-muted-foreground">
                      {monthLabel(d.date)}
                    </div>
                  )}
                  <Link
                    {...cursor.itemProps(i)}
                    to={`/log/${d.date}`}
                    data-id={d.date}
                    data-title={d.preview}
                    className="flex min-h-8 flex-wrap items-center gap-x-3 px-3 py-1 text-dense outline-none hover:bg-accent data-[cursor=true]:bg-accent"
                  >
                    <span className="w-10 shrink-0 tabular-nums text-muted-foreground">{d.date.slice(8)}</span>
                    {d.preview ? (
                      <span className="w-[calc(100%-3.25rem)] min-w-0 truncate sm:w-auto sm:flex-1">{d.preview}</span>
                    ) : (
                      <span className="w-[calc(100%-3.25rem)] min-w-0 truncate text-muted-foreground sm:w-auto sm:flex-1">No journal</span>
                    )}
                    <span className="ml-[3.25rem] flex min-w-0 items-center gap-3 sm:ml-0">
                      {d.report && (
                        <ToneBadge tone={STATUS_TONE[d.report.status_kind] ?? "neutral"} className="max-w-32 truncate" title={d.report.status_label}>
                          {statusLabel(d.report.status_kind, d.report.status_label)}
                        </ToneBadge>
                      )}
                      {d.event_count > 0 && (
                        <span className="shrink-0 text-xs text-muted-foreground">
                          {d.event_count} change{d.event_count === 1 ? "" : "s"}
                        </span>
                      )}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
          <aside className="min-w-0">
            <h2 className="mb-2 text-base font-semibold">Latest changes</h2>
            {data.feed.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nothing yet.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {data.feed.map((e, i) => (
                  <li key={i} className="text-sm break-words">
                    <span className="text-muted-foreground" title={e.ts}>
                      {relative(e.ts)}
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
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

function monthLabel(iso: string): string {
  const [y, m] = iso.split("-");
  return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString(undefined, { month: "short", year: "numeric" });
}
