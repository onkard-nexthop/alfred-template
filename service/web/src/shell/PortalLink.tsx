import { ArrowLeft } from "lucide-react";
import { useMemo } from "react";
import { portalUrl } from "./shortcuts";
import { Tip } from "./Tip";

/**
 * The portal row. Absent unless the page was opened through the portal, in the expanded and the
 * collapsed sidebar alike. The row keeps its height in both: "← Retinue" in the full sidebar, an
 * arrow icon centred in the rail. Nothing below it moves when the sidebar collapses.
 */
export function PortalLink() {
  const url = useMemo(portalUrl, []);
  if (!url) return null;
  return (
    <Tip label="Retinue portal (g u)" side="right">
      <a
        href={url}
        aria-label="Retinue portal"
        className="flex h-6 items-center rounded-sm px-2 text-xs text-muted-foreground hover:bg-accent hover:text-foreground group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:px-0"
      >
        <span className="group-data-[collapsible=icon]:hidden">← Retinue</span>
        <ArrowLeft aria-hidden="true" className="hidden size-4 group-data-[collapsible=icon]:block" />
      </a>
    </Tip>
  );
}
