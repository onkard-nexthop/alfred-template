import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "./dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./select";

const LONG_TEXT = "Move this task to a project whose name is long. ".repeat(5).slice(0, 200);
const LONG_OPTION = "An option label that keeps going far past the width of any trigger or popover. ".repeat(2).slice(0, 100).trim();

// jsdom has no layout, so these tests pin the classes and attributes that keep long text inside the
// box: min-w-0 on every grid or flex child, truncation, and the full text in a title.
describe("long text stays inside a dialog", () => {
  it("lets the content grid and the header shrink, and clamps the text", () => {
    render(
      <Dialog open>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{LONG_TEXT}</DialogTitle>
            <DialogDescription>{LONG_TEXT}</DialogDescription>
          </DialogHeader>
        </DialogContent>
      </Dialog>,
    );
    expect(screen.getByRole("dialog")).toHaveClass("*:min-w-0");
    const description = screen.getByText(LONG_TEXT, { selector: "[data-slot=dialog-description]" });
    expect(description.parentElement).toHaveClass("min-w-0", "*:min-w-0");
    const title = screen.getByRole("heading", { name: LONG_TEXT });
    expect(title).toHaveClass("min-w-0", "truncate");
    expect(title).toHaveAttribute("title", LONG_TEXT);
    expect(description).toHaveClass("min-w-0", "line-clamp-3", "break-words");
    expect(description).toHaveAttribute("title", LONG_TEXT);
  });

  it("leaves the title attribute off when the text is not a plain string", () => {
    render(
      <Dialog open>
        <DialogContent>
          <DialogTitle>
            <span>rich</span>
          </DialogTitle>
        </DialogContent>
      </Dialog>,
    );
    expect(screen.getByRole("heading", { name: "rich" })).not.toHaveAttribute("title");
  });
});

describe("a long select option stays inside its trigger and popover", () => {
  it("shrinks the trigger, truncates the value and the items, and caps the popover width", async () => {
    render(
      <Select defaultValue="long">
        <SelectTrigger aria-label="Project">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="long">{LONG_OPTION}</SelectItem>
          <SelectItem value="short">Short</SelectItem>
        </SelectContent>
      </Select>,
    );
    const trigger = screen.getByRole("combobox", { name: "Project" });
    expect(trigger).toHaveClass("min-w-0", "max-w-full");
    expect(trigger.className).toContain("*:data-[slot=select-value]:truncate");
    expect(trigger.className).toContain("*:data-[slot=select-value]:block");
    expect(trigger.className).not.toContain("select-value]:flex");
    trigger.focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(document.querySelector("[data-slot=select-item]")).not.toBeNull());
    const item = document.querySelector<HTMLElement>("[data-slot=select-item] [title]");
    expect(item).not.toBeNull();
    expect(item).toHaveClass("min-w-0", "truncate");
    expect(item).toHaveAttribute("title", LONG_OPTION);
    expect(document.querySelector("[data-slot=select-content]")?.className).toContain(
      "max-w-[min(max(var(--radix-select-trigger-width),24rem),calc(100vw-2rem))]",
    );
  });
});
