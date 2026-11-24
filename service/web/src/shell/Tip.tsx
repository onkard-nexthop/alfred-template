import type { ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

/**
 * A real tooltip around one control. `title=` alone does not show on every browser.
 * Set `disabled` when the control is disabled, so the tip still opens on hover and focus.
 */
export function Tip({
  label,
  children,
  side = "top",
  disabled,
}: {
  label: ReactNode;
  children: ReactNode;
  side?: "top" | "bottom" | "left" | "right";
  disabled?: boolean;
}) {
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>{disabled ? <span className="inline-flex" tabIndex={0}>{children}</span> : children}</TooltipTrigger>
        <TooltipContent side={side}>{label}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}
