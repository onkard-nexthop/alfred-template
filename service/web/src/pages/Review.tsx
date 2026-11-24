import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useReview } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { useAcceptProposal, useHideFailed, useRejectProposal } from "@/hooks/useTaskActions";
import { originLabel } from "@/lib/feed";
import { absolute, relative } from "@/lib/format";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { useHotkeys } from "@/shell/useHotkeys";
import { useCursorFollowsId } from "@/hooks/useCursorFollowsId";
import { useListCursor } from "@/shell/useListCursor";

export default function Review() {
  return (
    <DataGuard what="the review queue">
      <ReviewPage />
    </DataGuard>
  );
}

function ReviewPage() {
  const { data, error, refetch, isLoading, isFetching } = useReview();
  const navigate = useNavigate();
  const accept = useAcceptProposal();
  const reject = useRejectProposal();
  const proposals = data?.proposals ?? [];
  const cursor = useListCursor(proposals.length, (i) => {
    const t = proposals[i].target;
    if (t) void navigate(`/tasks/${t}`);
  });

  useCursorFollowsId(cursor, proposals.map((p) => p.intent_id));

  useHotkeys([
    {
      keys: "a",
      run: () => {
        if (cursor.index < 0) return cursor.setIndex(0);
        const item = proposals[cursor.index];
        if (item) accept.mutate({ id: item.intent_id, comment: "", what: item.title || item.desc });
      },
    },
    {
      keys: "r",
      run: () => {
        if (cursor.index < 0) return cursor.setIndex(0);
        const item = proposals[cursor.index];
        if (item) reject.mutate({ id: item.intent_id, comment: "", what: item.title || item.desc });
      },
    },
  ]);

  const header = (
    <PageHeader description="When Alfred is unsure of an edit, or an edit cannot apply, it waits here." />
  );

  if (error && !data) {
    return (
      <div>
        {header}
        <QueryError what="the review queue" error={error} retrying={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div>
        {header}
        <RowsSkeleton className="max-w-240" rowClassName="h-24" />
      </div>
    );
  }

  return (
    <div>
      {header}
      {proposals.length === 0 && data.failed.length === 0 ? (
        <EmptyState title="No proposals yet">Proposals and failed edits show up here.</EmptyState>
      ) : (
        <div className="flex flex-col gap-6">
          {proposals.length > 0 && (
            <section>
              <h2 className="mb-2 text-base font-semibold">
                Proposals{" "}
                <span className="font-normal text-muted-foreground tabular-nums">{proposals.length}</span>
              </h2>
              <div className="flex flex-col gap-3" data-list>
                {proposals.map((item, i) => (
                  <ProposalCard
                    key={item.intent_id}
                    item={item}
                    cursorProps={cursor.itemProps(i)}
                    onAccept={(comment) => accept.mutate({ id: item.intent_id, comment, what: item.title || item.desc })}
                    onReject={(comment) => reject.mutate({ id: item.intent_id, comment, what: item.title || item.desc })}
                    busy={accept.isPending || reject.isPending}
                  />
                ))}
              </div>
            </section>
          )}
          {data.failed.length > 0 && (
            <section>
              <h2 className="mb-2 text-base font-semibold">
                Could not be applied{" "}
                <span className="font-normal text-muted-foreground tabular-nums">{data.failed.length}</span>
              </h2>
              <div className="flex flex-col gap-3">
                {data.failed.map((item) => (
                  <FailedCard key={item.intent_id} item={item} />
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}

function ProposalCard({
  item,
  cursorProps,
  onAccept,
  onReject,
  busy,
}: {
  item: { intent_id: string; op: string; origin: string; ts: string | null; target: string; title: string; desc: string; note: string };
  cursorProps: { ref: (el: HTMLElement | null) => void; "data-cursor": boolean };
  onAccept: (comment: string) => void;
  onReject: (comment: string) => void;
  busy: boolean;
}) {
  const [comment, setComment] = useState("");
  return (
    <article
      {...cursorProps}
      tabIndex={-1}
      className="max-w-240 rounded-xl border bg-card p-4 shadow-xs outline-none"
    >
      <div className="mb-1 flex items-center gap-2 text-xs text-muted-foreground">
        <span title={item.op}>From {originLabel(item.origin)}</span>
        <span className="flex-1" />
        {item.ts && (
          <span title={absolute(item.ts)}>{relative(item.ts)}</span>
        )}
      </div>
      <h3 className="text-sm font-semibold">
        {item.target && item.title ? (
          <Link to={`/tasks/${item.target}`} className="hover:underline">
            {item.title}
          </Link>
        ) : (
          item.title || item.desc
        )}
      </h3>
      {item.note && <p className="mt-1 text-sm text-muted-foreground">{item.note}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Input
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          placeholder="Why? (optional, goes in the Log)"
          aria-label="Comment"
          className="h-8 max-w-sm flex-1"
        />
        <Button size="sm" disabled={busy} onClick={() => onAccept(comment)}>
          Accept
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => onReject(comment)}>
          Reject
        </Button>
      </div>
    </article>
  );
}

function FailedCard({ item }: { item: { intent_id: string; op: string; origin: string; ts: string | null; target: string; title: string; desc: string; error: string } }) {
  const hide = useHideFailed();
  return (
    <article className="rounded-xl border border-destructive-line bg-destructive-soft p-4 shadow-xs">
      <div className="mb-1 flex items-center gap-2 text-xs text-muted-foreground">
        <span title={item.op}>From {originLabel(item.origin, "unknown")}</span>
        <span className="flex-1" />
        {item.ts && <span title={absolute(item.ts)}>{relative(item.ts)}</span>}
      </div>
      <h3 className="text-sm font-semibold">
        {item.target && item.title ? (
          <Link to={`/tasks/${item.target}`} className="hover:underline">
            {item.title}
          </Link>
        ) : (
          item.title || item.desc
        )}
      </h3>
      {item.error && <p className="mt-1 text-sm text-destructive">{item.error}</p>}
      <div className="mt-3">
        <Button size="sm" variant="outline" disabled={hide.isPending} onClick={() => hide.mutate({ id: item.intent_id, what: item.title || item.desc })}>
          Hide
        </Button>
      </div>
    </article>
  );
}
