import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const src = (name: string) => readFileSync(`src/pages/${name}.tsx`, "utf8");

describe("page width", () => {
  it.each(["Today", "Projects", "Project", "Person", "Review", "History", "Log", "People"])(
    "%s has no root width cap",
    (name) => {
      expect(src(name)).not.toMatch(/<div className="max-w-(300|240|180)">/);
    },
  );

  it("caps the reading pages at 960px", () => {
    expect(src("LogDay")).toContain('<div className="flex max-w-240 flex-col">');
    expect(src("Project")).toContain('className="md max-w-240"');
    expect(src("Person")).toContain('className="md max-w-240"');
  });

  it("caps the Review proposal cards at 960px", () => {
    expect(src("Review")).toContain("max-w-240 rounded-xl border bg-card");
  });

  it("grows the Today side channel with the screen", () => {
    const today = src("Today");
    expect(today).toContain("lg:grid-cols-[minmax(0,1fr)_18rem]");
    expect(today).toContain("xl:grid-cols-[minmax(0,1fr)_22rem]");
    expect(today).toContain("2xl:grid-cols-[minmax(0,1fr)_24rem]");
  });

  it("sizes the aside column in rem with a shrinkable main column", () => {
    for (const name of ["Project", "Person"]) {
      expect(src(name)).toContain("lg:grid-cols-[minmax(0,1fr)_20rem]");
      expect(src(name)).not.toContain("_320px");
      expect(src(name)).toContain('<aside className="');
      expect(src(name)).toMatch(/<aside className="[^"]*min-w-0/);
    }
  });

  it("builds mini task rows from TaskRow, whose title shrinks and truncates", () => {
    const mini = readFileSync("src/components/MiniTaskList.tsx", "utf8");
    expect(mini).toContain("<TaskRow");
    expect(readFileSync("src/components/TaskRow.tsx", "utf8")).toContain("min-w-0 flex-1 truncate");
  });
});
