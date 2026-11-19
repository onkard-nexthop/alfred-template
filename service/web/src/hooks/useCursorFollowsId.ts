import { useEffect, useRef } from "react";
import type { ListCursor } from "@/shell/useListCursor";

/**
 * Keep a list cursor on the same item when a refetch reorders or grows the list. `ids` holds one
 * id per row, in row order. The list cursor keeps an index, so this moves the index to the row the
 * remembered item now has. An item that left the list keeps the index the list cursor clamped to.
 */
export function useCursorFollowsId(cursor: ListCursor, ids: string[]) {
  const cursorId = useRef<string | null>(null);
  const idKey = ids.join("\n");
  // Declared first, so a refetch runs it before the second effect forgets the item.
  useEffect(() => {
    const id = cursorId.current;
    if (!id || cursor.index < 0 || ids[cursor.index] === id) return;
    const idx = ids.indexOf(id);
    if (idx >= 0) cursor.setIndex(idx);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idKey]);
  useEffect(() => {
    cursorId.current = cursor.index >= 0 ? (ids[cursor.index] ?? null) : null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cursor.index]);
}
