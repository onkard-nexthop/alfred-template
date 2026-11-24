import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const src = (n: string) => readFileSync(`src/pages/${n}.tsx`, "utf8");

describe("empty states", () => {
  it.each([
    ["Today", "Nothing due today"],
    ["Board", "No tasks yet"],
    ["Log", "No entries yet"],
    ["Review", "No proposals yet"],
  ])("%s titles its empty state %s", (n, title) => {
    expect(src(n)).toContain(`<EmptyState title="${title}"`);
  });

  it("keeps key hints out of body copy", () => {
    for (const n of ["Today", "Board", "Log", "Review"]) expect(src(n), n).not.toMatch(/EmptyState[^>]*>[^<]*Press [A-Z]\b/);
  });
});

describe("filters", () => {
  it.each(["Board", "People", "History"])("%s uses the shared FilterInput and has no own slash binding", (n) => {
    const s = src(n);
    expect(s).toContain("<FilterInput");
    expect(s).not.toContain('keys: "/"');
    expect(s).toContain("Clear filters");
  });
});

describe("secondary empties", () => {
  it("People offers New person when empty", () => {
    expect(src("People")).toMatch(/title="No people yet"\s+action=\{[\s\S]*?New person/);
  });
  it("the task drawer log empty is a muted line", () => {
    expect(src("Task")).toContain('<p className="text-sm text-muted-foreground">No log entries yet.');
    expect(src("Task")).not.toContain('<EmptyState title="No log entries"');
  });
});

describe("banners and cards", () => {
  it.each(["Project", "Person"])("%s shows a parse error as a destructive Alert", (n) => {
    const s = src(n);
    expect(s).toContain('<Alert variant="destructive" className="mb-4">');
    expect(s).not.toContain("bg-destructive-soft px-3 py-2");
  });
  it("cards are rounded-xl with a shadow and no ring or ring border", () => {
    for (const n of ["LogDay", "Review", "People", "Today"]) expect(src(n), n).not.toMatch(/rounded-lg border (bg-card|border-destructive)/);
    expect(src("Review")).not.toContain("data-[cursor=true]:ring");
    expect(src("Projects")).not.toContain("data-[cursor=true]:border-ring");
    expect(src("LogDay")).toContain("rounded-xl border bg-card p-4 shadow-xs");
  });
});

describe("rows and asides", () => {
  it.each(["People", "Log", "History"])("%s rows are 32px dense rows with a bottom border in one card", (n) => {
    const s = src(n);
    expect(s).toContain("min-h-8");
    expect(s).toContain("text-dense");
    expect(s).toMatch(/border-b[^"]*last:border-b-0|last:border-b-0/);
    expect(s).toContain("rounded-xl border bg-card shadow-xs");
  });
  it("Log shows No journal in muted text and stacks the chip under the title on phones", () => {
    const s = src("Log");
    expect(s).toContain("text-muted-foreground sm:w-auto sm:flex-1\">No journal");
    expect(s).toContain("ml-[3.25rem]");
  });
  it("LogDay drops the aside column when there are no changes", () => {
    const s = src("LogDay");
    expect(s).toContain('data.events.length > 0 ? "lg:grid-cols-[minmax(0,1fr)_20rem]" : ""');
    expect(s).toContain("{data.events.length > 0 && (\n          <aside");
  });
  it("Board tabs use the outline toggle style", () => {
    const s = src("Board");
    expect(s).toContain("rounded-md border bg-card p-0");
    expect(s).toContain("data-[state=active]:bg-primary");
  });
});
