import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useListCursor } from "./useListCursor";

function List({ rows, onOpen }: { rows: string[]; onOpen: (i: number) => void }) {
  const cursor = useListCursor(rows.length, onOpen);
  return (
    <ul>
      {rows.map((r, i) => (
        <li key={r} {...cursor.itemProps(i)}>
          {r}
        </li>
      ))}
    </ul>
  );
}

const press = (key: string) => fireEvent.keyDown(document.body, { key });
const cursorRow = () => document.querySelector('[data-cursor="true"]')?.textContent ?? null;

describe("useListCursor", () => {
  it("starts with no cursor row", () => {
    render(<List rows={["a", "b"]} onOpen={vi.fn()} />);
    expect(cursorRow()).toBeNull();
  });

  it("moves with j and k and stops at the ends", () => {
    render(<List rows={["a", "b", "c"]} onOpen={vi.fn()} />);
    press("j");
    expect(cursorRow()).toBe("a");
    press("j");
    press("j");
    press("j");
    expect(cursorRow()).toBe("c");
    press("k");
    expect(cursorRow()).toBe("b");
    press("k");
    press("k");
    expect(cursorRow()).toBe("a");
  });

  it("moves with the arrow keys", () => {
    render(<List rows={["a", "b"]} onOpen={vi.fn()} />);
    press("ArrowDown");
    press("ArrowDown");
    expect(cursorRow()).toBe("b");
    press("ArrowUp");
    expect(cursorRow()).toBe("a");
  });

  it("opens the cursor row with Enter and o", () => {
    const onOpen = vi.fn();
    render(<List rows={["a", "b"]} onOpen={onOpen} />);
    press("Enter");
    expect(onOpen).not.toHaveBeenCalled();
    press("j");
    press("j");
    press("Enter");
    press("o");
    expect(onOpen.mock.calls).toEqual([[1], [1]]);
  });

  it("clears the cursor on Esc", () => {
    render(<List rows={["a", "b"]} onOpen={vi.fn()} />);
    press("j");
    press("Escape");
    expect(cursorRow()).toBeNull();
  });

  it("keeps the cursor inside a list that shrinks", () => {
    const { rerender } = render(<List rows={["a", "b", "c"]} onOpen={vi.fn()} />);
    press("j");
    press("j");
    press("j");
    rerender(<List rows={["a"]} onOpen={vi.fn()} />);
    expect(cursorRow()).toBe("a");
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("does nothing on an empty list", () => {
    const onOpen = vi.fn();
    render(<List rows={[]} onOpen={onOpen} />);
    press("j");
    press("o");
    expect(onOpen).not.toHaveBeenCalled();
  });
});
