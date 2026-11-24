import { useCallback, useRef } from "react";

/**
 * Focus returns to the opener when an overlay closes.
 * Call `remember()` when the overlay opens. Pass `onCloseAutoFocus` to the overlay content.
 */
export function useReturnFocus(): { remember: () => void; onCloseAutoFocus: (e: Event) => void } {
  const opener = useRef<HTMLElement | null>(null);
  const remember = useCallback(() => {
    const el = document.activeElement;
    opener.current = el instanceof HTMLElement && el !== document.body ? el : null;
  }, []);
  const onCloseAutoFocus = useCallback((e: Event) => {
    const el = opener.current;
    if (el && el.isConnected) {
      e.preventDefault();
      el.focus();
    }
  }, []);
  return { remember, onCloseAutoFocus };
}
