import { useMemo, useState } from "react";
import { useHistory } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { FilterInput } from "@/components/FilterInput";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { relative, absolute } from "@/lib/format";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { Tip } from "@/shell/Tip";

export interface CommitRow {
  sha: string;
  subject: string;
  auto: boolean;
}

/** Commits matching the query (subject or sha), optionally excluding automated ones. */
export function filterCommits<T extends CommitRow>(commits: T[], query: string, humanOnly: boolean): T[] {
  const q = query.trim().toLowerCase();
  return commits.filter((c) => {
    if (humanOnly && c.auto) return false;
    if (!q) return true;
    return `${c.subject} ${c.sha}`.toLowerCase().includes(q);
  });
}

export default function History() {
  return (
    <DataGuard what="the commit history">
      <HistoryPage />
    </DataGuard>
  );
}

function HistoryPage() {
  const { data, error, refetch, isLoading, isFetching } = useHistory();
  const [q, setQ] = useState("");
  const [humanOnly, setHumanOnly] = useState(false);
  const commits = data?.commits ?? [];
  const filtered = useMemo(() => filterCommits(commits, q, humanOnly), [commits, q, humanOnly]);

  const header = (
    <PageHeader description="Every change is an ordinary commit. To undo one, revert it from the command line." />
  );

  if (error && !data) {
    return (
      <div>
        {header}
        <QueryError what="the commit history" error={error} retrying={isFetching} onRetry={() => void refetch()} />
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

  return (
    <div>
      {header}
      {commits.length === 0 ? (
        <EmptyState title="No commits to show">The repo has no history yet, or git is not available here.</EmptyState>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <FilterInput noun="commits" value={q} onChange={setQ} />
            <Tip label={`${data.auto} of the last ${commits.length} were automated`}>
              <Button
                size="sm"
                variant={humanOnly ? "secondary" : "outline"}
                aria-pressed={humanOnly}
                onClick={() => setHumanOnly((v) => !v)}
              >
                Hide automated commits
              </Button>
            </Tip>
            {(q || humanOnly) && (
              <span className="text-xs text-muted-foreground">
                {filtered.length} of {commits.length}
              </span>
            )}
          </div>
          {filtered.length === 0 ? (
            <EmptyState
              title="No matches"
              action={
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setQ("");
                    setHumanOnly(false);
                  }}
                >
                  Clear filters
                </Button>
              }
            >
              No commit matches those filters.
            </EmptyState>
          ) : (
            <ul className="flex flex-col overflow-hidden rounded-xl border bg-card shadow-xs" data-list>
              {filtered.map((c) => (
                <li
                  key={c.sha}
                  data-id={c.sha}
                  data-title={`${c.subject} ${c.sha}`}
                  className="flex min-h-8 items-center gap-3 border-b px-3 text-dense last:border-b-0"
                >
                  <span className="w-16 shrink-0 tabular-nums text-muted-foreground" title={absolute(c.at)}>
                    {relative(c.at)}
                  </span>
                  <span className="min-w-0 flex-1 truncate" title={c.subject}>
                    {c.subject}
                  </span>
                  <code className="shrink-0 text-xs text-muted-foreground">{c.sha}</code>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
