import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * The loading state under a page header: three rows shaped like the content, 8px apart.
 * `className` carries the page's width cap. `rowClassName` sets the row height.
 */
export function RowsSkeleton({ className, rowClassName = "h-10" }: { className?: string; rowClassName?: string }) {
  return (
    <div aria-busy="true" aria-label="Loading" className={cn("flex flex-col gap-2", className)}>
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className={cn("w-full", rowClassName)} />
      ))}
    </div>
  );
}

/** The Projects loading state: three cards in the page's card grid. */
export function CardsSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-28 w-full rounded-xl" />
      ))}
    </div>
  );
}
