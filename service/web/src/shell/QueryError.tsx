import { Alert, AlertDescription } from "@/components/ui/alert";
import { isRefused } from "@/api/api";
import { Button } from "@/components/ui/button";

/**
 * The one error state for data that did not load. It shows the service's own words only for a
 * refused file (503, a newer schema). Every other failure gets the plain line.
 * Render it under the page header and intro. It never replaces them.
 */
export function QueryError({ what, onRetry, retrying, error }: { what: string; onRetry: () => void; retrying?: boolean; error?: unknown }) {
  return (
    <Alert variant="destructive" role="alert">
      <AlertDescription className="flex items-center justify-between gap-2">
        <span>{isRefused(error) ? (error as Error).message : `Can't load ${what}.`}</span>
        <Button variant="outline" size="sm" onClick={onRetry} disabled={retrying}>
          Retry
        </Button>
      </AlertDescription>
    </Alert>
  );
}
