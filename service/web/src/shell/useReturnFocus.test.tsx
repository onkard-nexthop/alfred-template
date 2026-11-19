import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { useReturnFocus } from "./useReturnFocus";

function Host() {
  const [open, setOpen] = useState(false);
  const focus = useReturnFocus();
  return (
    <>
      <button
        onClick={() => {
          focus.remember();
          setOpen(true);
        }}
      >
        opener
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent onCloseAutoFocus={focus.onCloseAutoFocus}>
          <DialogTitle>Title</DialogTitle>
          <DialogDescription>Body</DialogDescription>
        </DialogContent>
      </Dialog>
    </>
  );
}

describe("useReturnFocus", () => {
  it("focuses the opener when the dialog closes", async () => {
    render(<Host />);
    const opener = screen.getByRole("button", { name: "opener" });
    await userEvent.click(opener);
    await screen.findByRole("dialog");
    expect(opener).not.toHaveFocus();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(opener).toHaveFocus();
  });
});
