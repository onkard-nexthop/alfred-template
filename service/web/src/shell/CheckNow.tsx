import { Check, Loader2, RefreshCw } from "lucide-react";
import { agent } from "@/agent";
import { Button } from "@/components/ui/button";
import { CHECK_POLL_MS, CHECK_TIMEOUT_MS, useCheckNow } from "./checkNow";
import { Tip } from "./Tip";
import { useStatus } from "./useShellQueries";

/**
 * Asks the agent to look for new work now. It posts to `agent.checkNowEndpoint`, then reads
 * "Requested" until the job starts. A failed post reads "Can't reach <Agent>. Retry.".
 * Use it for a check. A plain Refresh only re-fetches the screen.
 */
export function CheckNow({ pollMs = CHECK_POLL_MS, timeoutMs = CHECK_TIMEOUT_MS }: { pollMs?: number; timeoutMs?: number }) {
  const { phase, request } = useCheckNow(pollMs, timeoutMs);
  const { data } = useStatus();
  const offline = data?.online === false;
  const requested = phase === "requested";
  const busy = phase === "posting";
  const off = offline || requested || busy;
  const tip = offline
    ? `${agent.name} is offline`
    : requested
      ? `Asked ${agent.name} to look now. It starts when ${agent.name} is free.`
      : `Ask ${agent.name} to look for new work now`;
  return (
    <Tip label={tip} disabled={off} side="bottom">
      <Button
        variant="outline"
        size="sm"
        className={phase === "failed" ? "text-destructive" : undefined}
        disabled={off}
        onClick={() => void request()}
      >
        {busy ? (
          <Loader2 className="animate-spin" aria-hidden="true" />
        ) : requested ? (
          <Check aria-hidden="true" />
        ) : (
          <RefreshCw aria-hidden="true" />
        )}
        {requested ? "Requested" : phase === "failed" ? `Can't reach ${agent.name}. Retry.` : "Check now"}
      </Button>
    </Tip>
  );
}
