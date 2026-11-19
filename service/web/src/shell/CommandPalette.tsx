import { useMemo } from "react";
import { useNavigate } from "react-router";
import { agent } from "@/agent";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from "@/components/ui/command";
import { Kbd } from "./Kbd";
import { portalUrl } from "./shortcuts";
import { useSearchIndex, type SearchItem } from "./useShellQueries";

const substring = (value: string, search: string): number => (value.toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0);

/** Pages, Retinue portal, Keyboard shortcuts, then items from /api/search-index. */
export function CommandPalette({
  open,
  onOpenChange,
  openSheet,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  openSheet: () => void;
  onCloseAutoFocus?: (e: Event) => void;
}) {
  const navigate = useNavigate();
  const { data } = useSearchIndex(open);
  const portal = useMemo(portalUrl, []);

  const byKind = useMemo(() => {
    const out = new Map<string, SearchItem[]>();
    for (const it of data?.items ?? []) out.set(it.kind, [...(out.get(it.kind) ?? []), it]);
    return [...out];
  }, [data]);

  const run = (fn: () => void) => () => {
    onOpenChange(false);
    fn();
  };

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} title="Command palette" description="Search pages and items" showCloseButton={false} filter={substring} onCloseAutoFocus={onCloseAutoFocus}>
      <CommandInput placeholder="Search pages and items" aria-label="Command palette" />
      <CommandList>
        <CommandEmpty>No match.</CommandEmpty>
        <CommandGroup heading="Pages">
          {agent.pages.map((p) => (
            <CommandItem key={p.to} value={`page ${p.label}`} onSelect={run(() => navigate(p.to))}>
              <p.icon aria-hidden="true" />
              <span>{p.label}</span>
              <CommandShortcut>
                <Kbd keys={p.keys} />
              </CommandShortcut>
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandGroup heading="Retinue">
          {portal && (
            <CommandItem value="Retinue portal" onSelect={run(() => void (location.href = portal))}>
              <span>Retinue portal</span>
              <CommandShortcut>
                <Kbd keys="g u" />
              </CommandShortcut>
            </CommandItem>
          )}
          <CommandItem value="Keyboard shortcuts" onSelect={run(openSheet)}>
            <span>Keyboard shortcuts</span>
            <CommandShortcut>
              <Kbd keys="?" />
            </CommandShortcut>
          </CommandItem>
        </CommandGroup>
        {byKind.map(([kind, items]) => (
          <CommandGroup key={kind} heading={kind}>
            {items.map((it) => (
              <CommandItem key={it.id} value={`${it.id} ${it.title}`} onSelect={run(() => navigate(it.href))}>
                <span className="truncate">
                  {it.id} {it.title}
                </span>
                {it.hint && <CommandShortcut>{it.hint}</CommandShortcut>}
              </CommandItem>
            ))}
          </CommandGroup>
        ))}
      </CommandList>
    </CommandDialog>
  );
}
