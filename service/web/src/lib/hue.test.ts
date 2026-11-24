import { describe, expect, it } from "vitest";
import { hueColor } from "./hue";

describe("hueColor", () => {
  it("maps every hue word the API sends to a distinct value", () => {
    const words = ["indigo", "teal", "amber", "rose", "violet", "green", "sky", "orange", "pink", "lime"];
    expect(new Set(words.map(hueColor)).size).toBe(10);
  });
  it("falls back to grey", () => {
    expect(hueColor("")).toBe(hueColor("gray"));
    expect(hueColor("nope")).toBe(hueColor("gray"));
  });
});
