import { useEffect, useState, type ReactNode } from "react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { RichHtml } from "@/components/RichHtml";
import { Composer } from "@/shell/Composer";

export interface DescriptionEditorProps {
  /** Heading above the text. Empty keeps only the Edit button. */
  heading?: string;
  /** The Markdown source the box starts from. */
  raw: string;
  /** The rendered text shown while not editing. */
  html: string;
  emptyText: string;
  htmlClassName?: string;
  /** Runs on Save and on Cmd+Enter. Call `done` when the write was queued. */
  onSave: (body: string, done: () => void) => void;
  busy?: boolean;
  /** A line above the box while editing. */
  hint?: ReactNode;
  /** Esc leaves the box, asking first when there are unsaved changes. */
  escCancels?: boolean;
  fieldClassName?: string;
  /** The line in the discard dialog. */
  discardText?: string;
}

/** The task Description editor: Edit button, a Composer with Save and Cancel, and a
 * confirm dialog before unsaved changes are dropped. Task and day pages share it. */
export function DescriptionEditor({
  heading = "Description",
  raw,
  html,
  emptyText,
  htmlClassName = "md text-sm",
  onSave,
  busy,
  hint,
  escCancels,
  fieldClassName = "min-h-32",
  discardText = "Your changes are not saved.",
}: DescriptionEditorProps) {
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState(raw);
  const [confirmCancel, setConfirmCancel] = useState(false);

  useEffect(() => setBody(raw), [raw]);

  const discard = () => (setBody(raw), setEditing(false), setConfirmCancel(false));
  const cancel = () => (body === raw ? discard() : setConfirmCancel(true));

  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <h3 className="text-sm font-semibold">{heading}</h3>
        {!editing && (
          <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
            Edit
          </Button>
        )}
      </div>
      {editing ? (
        <div
          onKeyDown={(e) => {
            if (escCancels && e.key === "Escape" && !confirmCancel) {
              e.preventDefault();
              cancel();
            }
          }}
        >
          {hint && <p className="mb-2 text-xs text-muted-foreground">{hint}</p>}
          <Composer
            label={heading || "Edit"}
            value={body}
            onChange={setBody}
            onSubmit={() => onSave(body, () => setEditing(false))}
            submitLabel="Save"
            busy={busy}
            blocked={body === raw}
            fieldClassName={fieldClassName}
            autoFocus={escCancels}
          >
            <Button variant="outline" size="sm" onClick={cancel}>
              Cancel
            </Button>
          </Composer>
        </div>
      ) : html ? (
        <RichHtml className={htmlClassName} html={html} />
      ) : (
        <p className="text-sm text-muted-foreground">{emptyText}</p>
      )}
      <AlertDialog open={confirmCancel} onOpenChange={setConfirmCancel}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Discard this edit?</AlertDialogTitle>
            <AlertDialogDescription>{discardText}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep editing</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={discard}>
              Discard
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
