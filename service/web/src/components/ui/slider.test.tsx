import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Slider } from "./slider";

function Demo() {
  const [value, setValue] = useState([10]);
  return (
    <>
      <Slider aria-label="Volume" value={value} onValueChange={setValue} min={0} max={20} step={1} />
      <output>{value[0]}</output>
    </>
  );
}

describe("Slider", () => {
  it("renders a labelled thumb with the current value", () => {
    render(<Demo />);
    const thumb = screen.getByRole("slider", { name: "Volume" });
    expect(thumb).toHaveAttribute("aria-valuenow", "10");
  });

  it("changes the value from the keyboard", async () => {
    render(<Demo />);
    screen.getByRole("slider", { name: "Volume" }).focus();
    await userEvent.keyboard("{ArrowRight}{ArrowRight}{ArrowLeft}");
    expect(screen.getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "11");
    expect(screen.getByRole("status")).toHaveTextContent("11");
  });
});
