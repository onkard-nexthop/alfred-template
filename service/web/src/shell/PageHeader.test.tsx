import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PageHeader } from "./PageHeader";

describe("PageHeader", () => {
  it("pushes the actions to the right edge, also when they wrap below the intro", () => {
    render(<PageHeader description="A long intro" actions={<button>Go</button>} />);
    const row = screen.getByText("A long intro").parentElement?.parentElement as HTMLElement;
    expect(row).toHaveClass("w-full");
    expect(screen.getByRole("button", { name: "Go" }).parentElement).toHaveClass("ml-auto");
  });

  it("renders nothing without content", () => {
    const { container } = render(<PageHeader />);
    expect(container).toBeEmptyDOMElement();
  });
});
