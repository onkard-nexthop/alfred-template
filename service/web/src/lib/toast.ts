import { toast } from "sonner";
import { friendlyError } from "@/api/api";

const ERROR_MS = 8000;
const shown = new Set<string | number>();

/** Remove error toasts that are still on screen. A new action calls this. */
export function dismissStaleErrors(): void {
  for (const id of shown) toast.dismiss(id);
  shown.clear();
}

/** A failed write. It replaces older error toasts and closes itself after 8 s. */
export function toastError(what: string, e: unknown): void {
  dismissStaleErrors();
  const id = toast.error(`${what}. ${friendlyError(e)}`, {
    duration: ERROR_MS,
    closeButton: true,
    onDismiss: (t) => void shown.delete(t.id),
    onAutoClose: (t) => void shown.delete(t.id),
  });
  shown.add(id);
}

/** A short success note. Four words or fewer. It also clears stale error toasts. */
export function toastDone(what: string): void {
  dismissStaleErrors();
  toast.success(what, { duration: 3000 });
}

/** A success note with an Undo button. It stays up for 8 s so the owner has time to click. */
export function toastUndo(what: string, onUndo: () => void): void {
  dismissStaleErrors();
  toast.success(what, { duration: 8000, action: { label: "Undo", onClick: onUndo } });
}
