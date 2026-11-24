import { useEffect, useRef, useState } from "react";
import { Composer } from "@/shell/Composer";
import { clearDraft, getDraft, setDraft } from "@/lib/noteDrafts";

/** False on touch screens, where a focused box would raise the keyboard. Tolerates a missing matchMedia (jsdom). */
export function canAutoFocus(): boolean {
  try {
    return !window.matchMedia?.("(pointer: coarse)").matches;
  } catch {
    return true;
  }
}

/** The "Add a note" box from the task drawer. Cmd+Enter adds. Task and day pages share it. */
/** `section` makes the heading a page section (h2, 16px). The default is a drawer sub-heading (h3). */
/** `autoFocus` puts the caret in the box when it mounts, except on touch screens. The focus lands after the
 * key event that opened the task, so an `o` or Enter never types into the box. */
export function NoteBox({
  onAdd,
  busy,
  section,
  autoFocus,
  draftKey,
}: {
  onAdd: (text: string, done: () => void) => void;
  busy?: boolean;
  section?: boolean;
  autoFocus?: boolean;
  /** Keeps the unsent text under this key (a task id). It is cleared when the note is sent. */
  draftKey?: string;
}) {
  const [note, setNote] = useState(() => (draftKey ? getDraft(draftKey) : ""));
  const change = (text: string) => {
    setNote(text);
    if (draftKey) setDraft(draftKey, text);
  };
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!autoFocus || !canAutoFocus()) return;
    const t = setTimeout(() => {
      const el = root.current?.querySelector("textarea");
      if (!el) return;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
    }, 0);
    return () => clearTimeout(t);
  }, [autoFocus]);
  return (
    <div ref={root} data-note-box>
      {section ? (
        <h2 className="mb-2 text-base font-semibold">Add a note</h2>
      ) : (
        <h3 className="mb-1 text-sm font-semibold">Add a note</h3>
      )}
      <Composer
        label="Note"
        value={note}
        onChange={change}
        onSubmit={() => onAdd(note, () => (change(""), draftKey && clearDraft(draftKey)))}
        submitLabel="Add note"
        busy={busy}
        blocked={!note.trim()}
        fieldClassName="min-h-16"
      />
    </div>
  );
}
