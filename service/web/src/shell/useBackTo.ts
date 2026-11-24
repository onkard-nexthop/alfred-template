import { useCallback, useEffect } from "react";
import { useLocation, useNavigate } from "react-router";

interface Entry {
  key: string;
  pathname: string;
}

// The entries this tab visited, in history order, and where we stand in them.
let entries: Entry[] = [];
let pos = -1;

/** Test hook: forget the trail. */
export function resetTrail(): void {
  entries = [];
  pos = -1;
}

/** Record each location. Call once, in the shell. */
export function useTrackHistory(): void {
  const { key, pathname } = useLocation();
  useEffect(() => {
    const known = entries.findIndex((e) => e.key === key);
    if (known >= 0) {
      pos = known;
      return;
    }
    // A new key is a push or a replace. A replace and a push both land at the end of the trail.
    entries = [...entries.slice(0, pos + 1), { key, pathname }];
    pos = entries.length - 1;
  }, [key, pathname]);
}

/**
 * Go back to `to`. When the previous history entry is `to`, step back.
 * Otherwise replace the current entry with `fallback`, so Back does not return here.
 */
export function useBackTo(to: string, fallback: string = to): () => void {
  const navigate = useNavigate();
  return useCallback(() => {
    if (pos > 0 && entries[pos - 1]?.pathname === to) void navigate(-1);
    else void navigate(fallback, { replace: true });
  }, [navigate, to, fallback]);
}
