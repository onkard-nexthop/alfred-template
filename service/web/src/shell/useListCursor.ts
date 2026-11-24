import { useCallback, useEffect, useRef, useState } from "react";
import { useHotkeys } from "./useHotkeys";

export interface ListCursor {
  /** The cursor row, or -1 when there is none. */
  index: number;
  setIndex: (i: number) => void;
  /** Spread onto each row. Marks the cursor row and lets it scroll into view. */
  itemProps: (i: number) => { ref: (el: HTMLElement | null) => void; "data-cursor": boolean };
}

/**
 * j / k (also arrows) move the cursor and focus the row. Enter and o open the cursor row. Esc clears it.
 * Register one list per page. `count` is the number of rows. `onOpen` gets the row index.
 */
export function useListCursor(count: number, onOpen: (index: number) => void): ListCursor {
  const [index, setIndexState] = useState(-1);
  const rows = useRef(new Map<number, HTMLElement>());
  const open = useRef(onOpen);
  open.current = onOpen;

  // Keep the cursor inside the list when it shrinks.
  useEffect(() => {
    setIndexState((i) => (i >= count ? count - 1 : i));
  }, [count]);

  const setIndex = useCallback(
    (i: number) => setIndexState(Math.max(-1, Math.min(count - 1, i))),
    [count],
  );

  useEffect(() => {
    const el = index >= 0 ? rows.current.get(index) : undefined;
    if (!el) return;
    // Focus the row. Enter then belongs to the row, even if a button had focus before.
    if (!el.matches("a[href], button, [tabindex]")) el.tabIndex = -1;
    el.focus({ preventScroll: true });
    el.scrollIntoView?.({ block: "nearest" });
  }, [index]);

  const move = (d: number) => {
    if (count === 0) return false;
    setIndexState((i) => Math.max(0, Math.min(count - 1, i < 0 ? 0 : i + d)));
  };
  const openRow = () => {
    if (index < 0 || index >= count) return false;
    open.current(index);
  };

  useHotkeys([
    { keys: "j", run: () => move(1) },
    { keys: "arrowdown", run: () => move(1) },
    { keys: "k", run: () => move(-1) },
    { keys: "arrowup", run: () => move(-1) },
    { keys: "enter", run: openRow },
    { keys: "o", run: openRow },
    { keys: "escape", run: () => (setIndexState(-1), false) },
  ]);

  const itemProps = (i: number) => ({
    ref: (el: HTMLElement | null) => {
      if (el) rows.current.set(i, el);
      else rows.current.delete(i);
    },
    "data-cursor": i === index,
  });

  return { index, setIndex, itemProps };
}
