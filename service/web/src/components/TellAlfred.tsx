import { useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Composer } from "@/shell/Composer";
import { useAsk } from "@/hooks/useTaskActions";
import { toastDone } from "@/lib/toast";

/** The `t` dialog: free text for Alfred to act on asynchronously. */
export function TellAlfred({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const [text, setText] = useState("");
  const ask = useAsk();

  const submit = () => {
    if (!text.trim()) return;
    ask.mutate(text.trim(), {
      onSuccess: () => {
        toastDone("Sent to Alfred");
        setText("");
        onOpenChange(false);
      },
    });
  };

  return (
    <Dialog open={open} onOpenChange={(o) => (onOpenChange(o), !o && setText(""))}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Tell Alfred</DialogTitle>
          <DialogDescription>A question, or something to change. Alfred answers when it can.</DialogDescription>
        </DialogHeader>
        <Composer
          label="Message"
          value={text}
          onChange={setText}
          onSubmit={submit}
          submitLabel="Send"
          busy={ask.isPending}
          blocked={!text.trim()}
          autoFocus
          fieldClassName="min-h-24"
        />
      </DialogContent>
    </Dialog>
  );
}
