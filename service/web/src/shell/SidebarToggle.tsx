import { PanelLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useSidebar } from "@/components/ui/sidebar";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

/** The top-left button. It collapses the sidebar, or opens the drawer on a phone. */
export function SidebarToggle() {
  const { isMobile, toggleSidebar } = useSidebar();
  const label = isMobile ? "Open menu" : "Toggle sidebar";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon" className="size-7 coarse:size-9" aria-label={label} data-sidebar="trigger" onClick={toggleSidebar}>
          <PanelLeft aria-hidden="true" />
        </Button>
      </TooltipTrigger>
      <TooltipContent side="bottom">{isMobile ? label : `${label} (⌘\\)`}</TooltipContent>
    </Tooltip>
  );
}
