import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./select";

function Demo() {
  const [value, setValue] = useState("a");
  return (
    <>
      <Select value={value} onValueChange={setValue}>
        <SelectTrigger aria-label="Order">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="a">Alpha</SelectItem>
          <SelectItem value="b">Beta</SelectItem>
        </SelectContent>
      </Select>
      <output>{value}</output>
    </>
  );
}

describe("Select", () => {
  it("renders a labelled trigger with the current value and a 36px minimum height", () => {
    render(<Demo />);
    const trigger = screen.getByRole("combobox", { name: "Order" });
    expect(trigger).toHaveTextContent("Alpha");
    expect(trigger).toHaveClass("min-h-9");
  });

  it("opens and changes the value from the keyboard", async () => {
    render(<Demo />);
    screen.getByRole("combobox", { name: "Order" }).focus();
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByRole("combobox", { name: "Order" })).toHaveTextContent("Beta");
    expect(screen.getByRole("status")).toHaveTextContent("b");
  });
});
