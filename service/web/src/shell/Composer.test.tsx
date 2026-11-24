import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Composer, type ComposerProps } from "./Composer";

function Host(props: Partial<ComposerProps> & { onSubmit: () => void }) {
  const [value, setValue] = useState(props.value ?? "");
  return <Composer label="Comment" submitLabel="Send" {...props} value={value} onChange={setValue} />;
}

describe("Composer", () => {
  it("labels the field and shows the Cmd+Enter hint by the button", () => {
    render(<Host onSubmit={vi.fn()} />);
    expect(screen.getByLabelText("Comment")).toBeInTheDocument();
    expect(screen.getByText("⌘")).toBeInTheDocument();
    expect(screen.getByText("↵")).toBeInTheDocument();
  });

  it("adds a newline on Enter and does not submit", async () => {
    const onSubmit = vi.fn();
    render(<Host onSubmit={onSubmit} />);
    const field = screen.getByLabelText("Comment");
    await userEvent.type(field, "one{Enter}two");
    expect(field).toHaveValue("one\ntwo");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("adds a newline on Shift+Enter", async () => {
    const onSubmit = vi.fn();
    render(<Host onSubmit={onSubmit} />);
    const field = screen.getByLabelText("Comment");
    await userEvent.type(field, "a{Shift>}{Enter}{/Shift}b");
    expect(field).toHaveValue("a\nb");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits on Cmd+Enter and Ctrl+Enter", () => {
    const onSubmit = vi.fn();
    render(<Host onSubmit={onSubmit} value="hello" />);
    const field = screen.getByLabelText("Comment");
    fireEvent.keyDown(field, { key: "Enter", metaKey: true });
    fireEvent.keyDown(field, { key: "Enter", ctrlKey: true });
    expect(onSubmit).toHaveBeenCalledTimes(2);
  });

  it("does not submit empty text", () => {
    const onSubmit = vi.fn();
    render(<Host onSubmit={onSubmit} value="   " />);
    fireEvent.keyDown(screen.getByLabelText("Comment"), { key: "Enter", metaKey: true });
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("submits from the button", async () => {
    const onSubmit = vi.fn();
    render(<Host onSubmit={onSubmit} value="hello" />);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("blocks submit while busy and keeps the text", () => {
    const onSubmit = vi.fn();
    render(<Host onSubmit={onSubmit} value="hello" busy />);
    const field = screen.getByLabelText("Comment");
    fireEvent.keyDown(field, { key: "Enter", metaKey: true });
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(field).toHaveValue("hello");
  });

  it("links an error to the field", () => {
    render(<Host onSubmit={vi.fn()} value="x" error="Could not save" />);
    const field = screen.getByLabelText("Comment");
    const err = screen.getByText("Could not save");
    expect(field).toHaveAttribute("aria-describedby", err.id);
    expect(field).toHaveAttribute("aria-invalid", "true");
  });

  it("shows why the buttons are off, only while they are off", async () => {
    render(<Host onSubmit={vi.fn()} whyOff="Nothing to send yet." />);
    expect(screen.getByText("Nothing to send yet.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Comment"), "hi");
    expect(screen.queryByText("Nothing to send yet.")).toBeNull();
  });
});
