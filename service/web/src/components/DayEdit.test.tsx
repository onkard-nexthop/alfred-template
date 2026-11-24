import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render as rtlRender, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DescriptionEditor } from "./DescriptionEditor";
import { NoteBox } from "./NoteBox";

// RichHtml reads the people list, so every render needs a query client.
function render(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return rtlRender(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const SOURCE = "# Daily Activity Report\n\n**Status:** draft\n\n## Work\n- did a thing\n";

function Editor(props: { onSave?: (b: string, d: () => void) => void; hint?: string }) {
  return (
    <DescriptionEditor
      heading=""
      raw={SOURCE}
      html="<p>rendered</p>"
      emptyText="Nothing"
      escCancels
      hint={props.hint}
      onSave={props.onSave ?? vi.fn()}
    />
  );
}

describe("DescriptionEditor on a day page", () => {
  it("shows the rendered report and opens a box prefilled with the source", async () => {
    render(<Editor hint="Draft: saved edits replace the text." />);
    expect(screen.getByText("rendered")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByRole("textbox")).toHaveValue(SOURCE);
    expect(screen.getByText("Draft: saved edits replace the text.")).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveFocus();
  });

  it("keeps Save off until the text changes, then saves on the button and on Cmd+Enter", async () => {
    const onSave = vi.fn();
    render(<Editor onSave={onSave} />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    const field = screen.getByRole("textbox");
    await userEvent.type(field, "- more");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenLastCalledWith(SOURCE + "- more", expect.any(Function));
    fireEvent.keyDown(field, { key: "Enter", metaKey: true });
    expect(onSave).toHaveBeenCalledTimes(2);
  });

  it("closes the box on Esc when nothing changed", async () => {
    render(<Editor />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByText("rendered")).toBeInTheDocument();
  });

  it("asks before Esc drops unsaved changes, and Keep editing returns to the box", async () => {
    render(<Editor />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    await userEvent.type(screen.getByRole("textbox"), "x");
    await userEvent.keyboard("{Escape}");
    expect(await screen.findByText("Discard this edit?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.getByRole("textbox")).toHaveValue(SOURCE + "x");
  });

  it("leaves edit mode when the save callback calls done", async () => {
    render(<Editor onSave={(_b, done) => done()} />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    await userEvent.type(screen.getByRole("textbox"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });
});

describe("NoteBox on a day page", () => {
  it("adds on the button and on Cmd+Enter, then clears the box", async () => {
    const onAdd = vi.fn((_t: string, done: () => void) => done());
    render(<NoteBox onAdd={onAdd} />);
    const add = screen.getByRole("button", { name: "Add note" });
    expect(add).toBeDisabled();
    const field = screen.getByLabelText("Note");
    await userEvent.type(field, "remember this");
    await userEvent.click(add);
    expect(onAdd).toHaveBeenCalledWith("remember this", expect.any(Function));
    expect(field).toHaveValue("");
    await userEvent.type(field, "again");
    fireEvent.keyDown(field, { key: "Enter", ctrlKey: true });
    expect(onAdd).toHaveBeenCalledTimes(2);
  });
});
