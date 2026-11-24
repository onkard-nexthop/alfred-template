/**
 * Keep each task's first occurrence across a sequence of groups (for example overdue, then
 * focus, then ranked), dropping later duplicates. Used so the combined list a page's task
 * keys and list cursor walk has no task twice.
 */
export function dedupeTasks<T extends { id: string }>(groups: T[][]): T[][] {
  const seen = new Set<string>();
  return groups.map((g) =>
    g.filter((t) => {
      if (seen.has(t.id)) return false;
      seen.add(t.id);
      return true;
    }),
  );
}

/** The id before or after `current` in `ids`, wrapping around. `undefined` when `current` is not in the list. */
export function stepId(ids: string[], current: string, dir: 1 | -1): string | undefined {
  if (ids.length === 0) return undefined;
  const i = ids.indexOf(current);
  if (i < 0) return undefined;
  return ids[(i + dir + ids.length) % ids.length];
}

/** The id that follows `current` in `ids` without wrapping; the previous id for the last one. `undefined` when `current` is not in the list or is the only one. */
export function nextAfter(ids: string[], current: string): string | undefined {
  const i = ids.indexOf(current);
  if (i < 0) return undefined;
  return ids[i + 1] ?? ids[i - 1];
}
