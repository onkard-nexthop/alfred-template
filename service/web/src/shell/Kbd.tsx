import { cn } from "@/lib/utils";

/** A key label. `keys` is space separated, and each token becomes one key cap. */
export function Kbd({ keys, children, className, kbdClassName }: { keys?: string; children?: string; className?: string; kbdClassName?: string }) {
  const tokens = (keys ?? children ?? "").split(" ").filter(Boolean);
  return (
    <span className={cn("inline-flex items-center gap-1 coarse:hidden", className)}>
      {tokens.map((t, i) => (
        <kbd
          key={i}
          className={cn(
            "inline-flex h-5 min-w-5 items-center justify-center rounded-sm border bg-muted px-1 text-xs font-medium text-muted-foreground tabular-nums",
            kbdClassName,
          )}
        >
          {t}
        </kbd>
      ))}
    </span>
  );
}
