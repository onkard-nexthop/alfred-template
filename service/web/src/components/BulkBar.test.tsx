import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { BulkBar } from "@/components/BulkBar";

const noop = () => {};

describe("BulkBar", () => {
  it("has an Archive button that calls onArchive", async () => {
    const onArchive = vi.fn();
    render(<BulkBar count={2} onDone={noop} onFocus={noop} onDeadline={noop} onMove={noop} onArchive={onArchive} onClear={noop} />);
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    expect(onArchive).toHaveBeenCalledTimes(1);
  });

  it("renders nothing with no selection", () => {
    const { container } = render(<BulkBar count={0} onDone={noop} onFocus={noop} onDeadline={noop} onMove={noop} onArchive={noop} onClear={noop} />);
    expect(container).toBeEmptyDOMElement();
  });
});
