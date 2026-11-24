import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useHotkeys } from "./useHotkeys";

function Harness({ run }: { run: (name: string) => void }) {
  useHotkeys([
    { keys: "j", run: () => run("j") },
    { keys: "?", run: () => run("?") },
    { keys: "g h", run: () => run("g h") },
    { keys: "mod+k", run: () => run("mod+k") },
    { keys: "escape", run: () => run("escape") },
  ]);
  return (
    <div>
      <input aria-label="field" />
      <button>press me</button>
    </div>
  );
}

const press = (key: string, init: KeyboardEventInit = {}, target: Element | Document = document.body) =>
  fireEvent.keyDown(target, { key, ...init });

describe("useHotkeys", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("runs a single key", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    press("j");
    press("?", { shiftKey: true });
    expect(run.mock.calls).toEqual([["j"], ["?"]]);
  });

  it("ignores single keys in a text field", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    press("j", {}, screen.getByLabelText("field"));
    expect(run).not.toHaveBeenCalled();
  });

  it("ignores single keys while Ctrl or Alt is held", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    press("j", { altKey: true });
    press("j", { ctrlKey: true });
    expect(run).not.toHaveBeenCalled();
  });

  it("runs Cmd+K and Ctrl+K everywhere, including in a text field", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    const field = screen.getByLabelText("field");
    press("k", { metaKey: true }, field);
    press("k", { ctrlKey: true }, field);
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("runs a g sequence within 1200 ms", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    press("g");
    vi.advanceTimersByTime(1000);
    press("h");
    expect(run).toHaveBeenCalledWith("g h");
  });

  it("drops a g sequence after 1200 ms", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    press("g");
    vi.advanceTimersByTime(1300);
    press("h");
    expect(run).not.toHaveBeenCalled();
  });

  it("cancels a g sequence on any other key", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    press("g");
    press("x");
    press("h");
    expect(run).not.toHaveBeenCalled();
  });

  it("leaves Enter on a focused button to the button", () => {
    const run = vi.fn();
    const Bound = () => {
      useHotkeys([{ keys: "enter", run }]);
      return <button>press me</button>;
    };
    render(<Bound />);
    press("Enter", {}, screen.getByRole("button", { name: "press me" }));
    expect(run).not.toHaveBeenCalled();
    press("Enter");
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("ignores single keys while a dialog is open but still runs Cmd+K", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("data-state", "open");
    document.body.appendChild(dialog);
    press("j");
    expect(run).not.toHaveBeenCalled();
    press("k", { metaKey: true });
    expect(run).toHaveBeenCalledWith("mod+k");
    dialog.remove();
  });

  it("blurs a text field on Esc instead of running the binding", () => {
    const run = vi.fn();
    render(<Harness run={run} />);
    const field = screen.getByLabelText("field");
    field.focus();
    press("Escape", {}, field);
    expect(field).not.toHaveFocus();
    expect(run).not.toHaveBeenCalled();
    press("Escape");
    expect(run).toHaveBeenCalledWith("escape");
  });

  it("stops listening after unmount", () => {
    const run = vi.fn();
    const { unmount } = render(<Harness run={run} />);
    unmount();
    press("j");
    expect(run).not.toHaveBeenCalled();
  });
});
