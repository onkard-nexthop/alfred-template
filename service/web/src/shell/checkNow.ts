import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { agent } from "@/agent";
import { fetchStatus } from "./useShellQueries";

export type CheckPhase = "idle" | "posting" | "requested" | "failed";

export const CHECK_POLL_MS = 2000;
export const CHECK_TIMEOUT_MS = 60_000;

/**
 * True once the asked-for job has started. `before` is the queued count read before the click,
 * `baseline` the count right after it, `now` the count at this poll. The job started when the
 * count fell below the baseline, or when the file was already claimed (the count is back at `before`).
 */
export function jobStarted(before: number | null, baseline: number, now: number): boolean {
  return now < baseline || (before !== null && now <= before);
}

/** The queued count in /api/status, read fresh. Null when the status cannot be read. */
async function readQueued(qc: QueryClient): Promise<number | null> {
  try {
    const s = await qc.fetchQuery({ queryKey: ["status"], queryFn: fetchStatus, staleTime: 0 });
    return s.queued ?? 0;
  } catch {
    return null;
  }
}

/** The state behind CheckNow: post to the agent's endpoint, then wait for the job to start. */
export function useCheckNow(pollMs: number = CHECK_POLL_MS, timeoutMs: number = CHECK_TIMEOUT_MS) {
  const qc = useQueryClient();
  const [phase, setPhase] = useState<CheckPhase>("idle");
  const watch = useRef<{ before: number | null; baseline: number } | null>(null);

  const request = useCallback(async () => {
    setPhase("posting");
    const before = await readQueued(qc);
    try {
      const res = await fetch(agent.checkNowEndpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      if (!res.ok) throw new Error("refused");
    } catch {
      setPhase("failed");
      return;
    }
    const after = await readQueued(qc);
    watch.current = { before, baseline: after ?? (before ?? 0) + 1 };
    setPhase("requested");
  }, [qc]);

  useEffect(() => {
    if (phase !== "requested") return;
    let live = true;
    const poll = setInterval(() => {
      void readQueued(qc).then((now) => {
        const w = watch.current;
        if (live && w && now !== null && jobStarted(w.before, w.baseline, now)) setPhase("idle");
      });
    }, pollMs);
    // The button never stays stuck.
    const stop = setTimeout(() => setPhase("idle"), timeoutMs);
    return () => {
      live = false;
      clearInterval(poll);
      clearTimeout(stop);
    };
  }, [phase, qc, pollMs, timeoutMs]);

  return { phase, request };
}
