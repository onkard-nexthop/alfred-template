import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { usePeople } from "@/api/queries";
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
import { FilterInput } from "@/components/FilterInput";
import { Label } from "@/components/ui/label";
import { RowsSkeleton } from "@/components/RowsSkeleton";
import { Textarea } from "@/components/ui/textarea";
import { useNewPerson } from "@/hooks/useTaskActions";
import { DataGuard } from "@/shell/DataGuard";
import { EmptyState } from "@/shell/EmptyState";
import { PageHeader } from "@/shell/PageHeader";
import { QueryError } from "@/shell/QueryError";
import { Tip } from "@/shell/Tip";
import { useHotkeys } from "@/shell/useHotkeys";
import { useListCursor } from "@/shell/useListCursor";

/** Names and roles that match the query, case-insensitively. */
export function filterPeople<T extends { name: string; role: string; org: string }>(people: T[], query: string): T[] {
  const q = query.trim().toLowerCase();
  if (!q) return people;
  return people.filter((p) => `${p.name} ${p.role} ${p.org}`.toLowerCase().includes(q));
}

export default function People() {
  return (
    <DataGuard what="people">
      <PeoplePage />
    </DataGuard>
  );
}

function PeoplePage() {
  const { data, error, refetch, isLoading, isFetching } = usePeople();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const navigate = useNavigate();
  const filtered = useMemo(() => filterPeople(data ?? [], q), [data, q]);
  const cursor = useListCursor(filtered.length, (i) => void navigate(`/people/${filtered[i].slug}`));
  useHotkeys([{ keys: "n", run: () => setOpen(true) }]);

  const header = (
    <PageHeader
      description="Everyone who comes up in your work, with a note on each."
      actions={
        <Tip label="New person (n)">
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus aria-hidden="true" />
            New person
          </Button>
        </Tip>
      }
    />
  );

  if (error && !data) {
    return (
      <div>
        {header}
        <QueryError what="people" error={error} retrying={isFetching} onRetry={() => void refetch()} />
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
      {data.length === 0 ? (
        <EmptyState
          title="No people yet"
          action={
            <Button size="sm" onClick={() => setOpen(true)}>
              <Plus aria-hidden="true" />
              New person
            </Button>
          }
        >
          Alfred adds a note on everyone who comes up in your work.
        </EmptyState>
      ) : (
        <>
          <FilterInput noun="people" className="mb-4" value={q} onChange={setQ} />
          {filtered.length === 0 ? (
            <EmptyState
              title="No matches"
              action={
                <Button variant="outline" size="sm" onClick={() => setQ("")}>
                  Clear filters
                </Button>
              }
            >
              No one matches that filter.
            </EmptyState>
          ) : (
            <ul className="flex flex-col overflow-hidden rounded-xl border bg-card shadow-xs" data-list>
              {filtered.map((p, i) => (
                <li key={p.slug} className="border-b last:border-b-0">
                  <Link
                    {...cursor.itemProps(i)}
                    to={`/people/${p.slug}`}
                    data-id={p.slug}
                    data-title={`${p.name} ${p.role} ${p.org}`}
                    className="flex min-h-8 items-center gap-3 px-3 text-dense outline-none hover:bg-accent data-[cursor=true]:bg-accent"
                  >
                    <Tip label={p.name}>
                      <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold">
                        {initials(p.name)}
                      </span>
                    </Tip>
                    <span className="font-medium">{p.name}</span>
                    {p.role && <span className="text-muted-foreground">{p.role}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <NewPersonDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase();
}

function NewPersonDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [org, setOrg] = useState("");
  const [slack, setSlack] = useState("");
  const [text, setText] = useState("");
  const create = useNewPerson();

  const submit = () => {
    if (!name.trim()) return;
    create.mutate(
      { name: name.trim(), role, org, slack_id: slack, text },
      {
        onSuccess: () => {
          setName("");
          setRole("");
          setOrg("");
          setSlack("");
          setText("");
          onOpenChange(false);
        },
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New person</DialogTitle>
          <DialogDescription>Alfred keeps a note on everyone who comes up in your work.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="person-name">Name</Label>
            <Input id="person-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoFocus />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="person-role">Role</Label>
              <Input id="person-role" value={role} onChange={(e) => setRole(e.target.value)} maxLength={120} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="person-org">Team</Label>
              <Input id="person-org" value={org} onChange={(e) => setOrg(e.target.value)} maxLength={120} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="person-slack">Slack ID</Label>
              <Input id="person-slack" value={slack} onChange={(e) => setSlack(e.target.value)} maxLength={32} />
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="person-note">Note</Label>
            <Textarea
              id="person-note"
              rows={2}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Who they are and how they relate to your work"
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
            Add
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
