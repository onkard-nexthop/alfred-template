import { describe, expect, it } from "vitest";
import { estimateLines, stripHtmlComments } from "./markdown";

describe("stripHtmlComments", () => {
  it("removes closed comments on one line and across lines", () => {
    expect(stripHtmlComments("a <!-- x --> b")).toBe("a  b");
    expect(stripHtmlComments("a\n<!--\nhidden\nstate\n-->\nb")).toBe("a\n\nb");
  });
  it("removes a comment that never closes", () => {
    expect(stripHtmlComments("keep <!-- cut here\nmore")).toBe("keep");
  });
  it("keeps text without comments", () => {
    expect(stripHtmlComments("plain `<b>` text")).toBe("plain `<b>` text");
  });
});

describe("estimateLines", () => {
  it("counts newlines and wraps long lines", () => {
    expect(estimateLines("a\nb\nc")).toBe(3);
    expect(estimateLines("x".repeat(200))).toBe(3);
    expect(estimateLines("")).toBe(1);
  });
});
