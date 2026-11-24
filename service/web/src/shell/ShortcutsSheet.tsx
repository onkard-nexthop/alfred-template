import { useMemo } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { agent } from "@/agent";
import { Kbd } from "./Kbd";
import { portalUrl, retinueKeys } from "./shortcuts";

/** Opens on `?`. Sections: Retinue, Go to, then the agent's own. */
export function ShortcutsSheet({
  open,
  onOpenChange,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCloseAutoFocus?: (e: Event) => void;
}) {
  const sections = useMemo(() => {
    const goTo: [string, string][] = agent.pages.map((p): [string, string] => [p.keys, p.label]);
    if (portalUrl()) goTo.push(["g u", "Retinue portal"]);
    return [{ title: "Retinue", rows: retinueKeys() }, { title: "Go to", rows: goTo }, ...agent.keySections];
  }, []);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto" onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Keyboard shortcuts</DialogTitle>
          <DialogDescription className="sr-only">Every key the app understands.</DialogDescription>
        </DialogHeader>
        {sections.map((s) => (
          <section key={s.title}>
            <h2 className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{s.title}</h2>
            {s.rows.map(([k, label]) => (
              <div key={k + label} className="flex min-h-8 items-center justify-between gap-4 text-dense">
                <span>{label}</span>
                <Kbd keys={k} />
              </div>
            ))}
          </section>
        ))}
      </DialogContent>
    </Dialog>
  );
}
