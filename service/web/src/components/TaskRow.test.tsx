import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { TaskRow } from "@/components/TaskRow";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

const TASK: TaskSummary = {
  id: "write-the-thing",
  title: "Write the thing",
  color: "violet",
  deadline: null,
  deprioritized: false,
  focus: false,
  kind: "task",
  overdue: false,
  pending: false,
  priority: null,
  project: "hiring",
  project_name: "Hiring",
  review: false,
  status: "open",
  updated: null,
  created: null,
};

const noop = () => {};
const cursorProps = { ref: () => {}, "data-cursor": false };

function renderRow(task: TaskSummary, onArchive: () => void = noop) {
  return render(
    <MemoryRouter>
      <TaskRow
        task={task}
        cursorProps={cursorProps}
        showProject
        selecting={false}
        selected={false}
        onToggleSelect={noop}
        onOpen={noop}
        onToggleDone={noop}
        onToggleFocus={noop}
        onDeadline={noop}
        onMove={noop}
        onArchive={onArchive}
      />
    </MemoryRouter>,
  );
}

describe("TaskRow", () => {
  it("marks the project color on a dot, never on the project name's text", () => {
    renderRow(TASK);
    const name = screen.getByText("Hiring");
    expect(name.style.color).toBe("");
    const dot = name.parentElement?.querySelector("span[aria-hidden='true']");
    expect(dot).toBeTruthy();
    expect(dot?.getAttribute("style")).toContain("background-color: rgb(139, 92, 246)");
    expect(name.parentElement?.className).toContain("text-muted-foreground");
  });

  it("swaps the chips for the hover actions in one grid cell, so nothing overlaps", () => {
    const { container } = renderRow({ ...TASK, deadline: "2026-01-01", priority: 2 });
    const actions = container.querySelector("[data-actions]");
    expect(actions?.className).toContain("opacity-0");
    expect(actions?.className).toContain("group-hover:opacity-100");
    expect(actions?.className).not.toContain("absolute");
    expect(actions?.className).not.toContain("bg-accent");
    const cell = actions?.parentElement;
    expect(cell?.className).toContain("grid");
    const chips = cell?.firstElementChild;
    expect(chips).not.toBe(actions);
    expect(chips?.className).toContain("group-hover:opacity-0");
    expect(chips?.textContent).toContain("2");
  });

  it("reserves no width at rest for a row without chips, and opens a flex item on hover", () => {
    const { container } = renderRow(TASK);
    const actions = container.querySelector("[data-actions]");
    expect(actions?.className).not.toContain("absolute");
    expect(actions?.className).not.toContain("bg-linear");
    const cell = actions?.parentElement;
    expect(cell?.className).toContain("max-w-0");
    expect(cell?.className).toContain("overflow-hidden");
    expect(cell?.className).toContain("group-hover:max-w-24");
    expect(cell?.className).toContain("group-focus-within:max-w-24");
    // The title is a flex item that can shrink, so it truncates before the actions.
    const title = container.querySelector("a");
    expect(title?.className).toContain("min-w-0");
    expect(title?.className).toContain("truncate");
  });

  it("gives a row with chips no collapsed cell", () => {
    const { container } = renderRow({ ...TASK, priority: 1 });
    expect(container.querySelector("[data-actions]")?.parentElement?.className).not.toContain("max-w-0");
  });

  it("keeps a focused task's star in the row", () => {
    const { container } = renderRow({ ...TASK, focus: true });
    expect(container.querySelector("[data-actions]")?.querySelector("[aria-label^='Remove']")).toBeNull();
    expect(container.querySelector("[data-actions] [aria-label='Archive']")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Remove .* from today/ })).toBeInTheDocument();
  });

  it("has an Archive button in the hover actions that calls onArchive", async () => {
    const onArchive = vi.fn();
    const { container } = renderRow(TASK, onArchive);
    const btn = container.querySelector("[data-actions]")?.querySelector("[aria-label='Archive']") as HTMLElement;
    expect(btn).toBeTruthy();
    expect(screen.getByRole("button", { name: "Archive" })).toBe(btn);
    await userEvent.click(btn);
    expect(onArchive).toHaveBeenCalledTimes(1);
  });
});
