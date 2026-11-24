import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (p: string) => readFileSync(`src/${p}`, "utf8");
const files = ["pages", "components"].flatMap((d) =>
  readdirSync(`src/${d}`)
    .filter((f) => f.endsWith(".tsx") && !f.endsWith(".test.tsx"))
    .map((f) => `${d}/${f}`),
);

describe("section headings", () => {
  it("never use uppercase labels", () => {
    for (const f of files) expect(read(f), f).not.toContain("uppercase");
  });

  it("Today section and side headings are 16px semibold", () => {
    const today = read("pages/Today.tsx");
    expect(today.match(/<h2 className="mb-[12] px-2 text-base font-semibold">/g)?.length).toBe(2);
    expect(read("components/SideList.tsx")).toContain("text-base font-semibold");
  });

  it("task group names are 13px semibold muted h3", () => {
    expect(read("pages/Board.tsx")).toContain('<h3 className="mb-1 px-2 text-[13px] font-semibold text-muted-foreground">');
    expect(read("pages/Today.tsx")).toContain('<h3 className="mb-0.5 px-2 text-[13px] font-semibold text-muted-foreground">');
    expect(read("pages/Log.tsx")).toContain("text-[13px] font-semibold text-muted-foreground");
  });

  it("the task drawer uses h3 sub-headings", () => {
    expect(read("pages/Task.tsx")).not.toContain("<h2");
  });
});

describe("section counts", () => {
  it.each(["Project", "Person", "Review", "LogDay"])("%s puts the count inside the h2", (n) => {
    const s = read(`pages/${n}.tsx`);
    expect(s).toContain('<span className="font-normal text-muted-foreground tabular-nums">');
    expect(s).not.toContain('<span className="text-xs text-muted-foreground">{data.');
  });
});

describe("section rhythm", () => {
  it("keeps 24px between sections and 8px under a heading", () => {
    for (const n of ["Project", "Review", "Person", "Log", "LogDay"]) expect(read(`pages/${n}.tsx`), n).toContain("gap-6");
    const today = read("pages/Today.tsx");
    expect(today).toContain('aria-label="Today\'s tasks" className="flex flex-col gap-6"');
    expect(today).toContain('<h2 className="mb-2 px-2 text-base font-semibold">{sec.title}</h2>');
    expect(today).toContain('"mb-4 last:mb-0"');
    expect(read("pages/Board.tsx")).toContain('<section className="mb-4">');
  });
});
