import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Kbd } from "./Kbd";

describe("Kbd", () => {
  it("makes one key cap per token and hides on touch screens", () => {
    const { container } = render(<Kbd keys="⌘ K" />);
    expect(screen.getByText("⌘")).toBeInTheDocument();
    expect(screen.getByText("K")).toBeInTheDocument();
    expect(container.firstElementChild).toHaveClass("coarse:hidden");
  });
});
