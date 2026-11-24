import type { ComponentProps } from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export type Tone = "neutral" | "success" | "warning" | "danger" | "primary";

const TONES: Record<Tone, string> = {
  neutral: "",
  success: "border-success-line bg-success-soft text-success",
  warning: "border-warning-line bg-warning-soft text-warning",
  danger: "border-destructive-line bg-destructive-soft text-destructive",
  primary: "border-primary/30 bg-primary/10 text-primary",
};

/** A small chip. Always carries text, so colour is never the only signal. */
export function ToneBadge({ tone = "neutral", className, ...props }: ComponentProps<typeof Badge> & { tone?: Tone }) {
  return <Badge variant="outline" className={cn("rounded-sm px-1.5 py-0 text-xs font-normal", TONES[tone], className)} {...props} />;
}
