import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useBackTo } from "@/shell/useBackTo";

/**
 * The one way back from a detail page (ui-guidelines D1). It returns to `to` through history
 * when the previous entry is that page, so scroll and filters survive; otherwise it opens
 * `fallback` (default `to`). `label` names the page, as in "Back to Board".
 */
export function BackLink({ to, label, fallback }: { to: string; label: string; fallback?: string }) {
  const back = useBackTo(to, fallback ?? to);
  return (
    <Button variant="ghost" size="sm" className="-ml-2 mb-2 self-start" onClick={back}>
      <ArrowLeft aria-hidden="true" />
      Back to {label}
    </Button>
  );
}
