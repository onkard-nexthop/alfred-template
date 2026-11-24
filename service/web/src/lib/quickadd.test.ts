import { describe, expect, it } from "vitest";
import { parseQuick } from "./quickadd";

const TODAY = new Date(2026, 10, 4); // Wed 2026-11-04
const PROJECTS = { "alfred-stack": "Alfred stack", warden: "Warden" };

describe("parseQuick", () => {
  it("parses a plain title with nothing else", () => {
    const p = parseQuick("Write the report", TODAY, PROJECTS);
    expect(p.title).toBe("Write the report");
    expect(p.project).toBe("");
    expect(p.chips).toEqual([]);
  });

  it("matches a project by slug or fuzzy name", () => {
    expect(parseQuick("fix the bug #warden", TODAY, PROJECTS).project).toBe("warden");
    expect(parseQuick("fix the bug #alfred", TODAY, PROJECTS).project).toBe("alfred-stack");
    const bad = parseQuick("fix the bug #nope", TODAY, PROJECTS);
    expect(bad.project).toBe("");
    expect(bad.chips[0]).toEqual({ text: 'No project "nope"', bad: true });
  });

  it("parses priority tokens", () => {
    expect(parseQuick("ship it !3", TODAY, PROJECTS).priority).toBe("3");
    expect(parseQuick("ship it !p12", TODAY, PROJECTS).priority).toBe("12");
  });

  it("parses a one-word deadline token", () => {
    const p = parseQuick("call mom ^tomorrow", TODAY, PROJECTS);
    expect(p.deadline).toBe("2026-11-05");
    expect(p.title).toBe("call mom");
  });

  it("parses a two-word deadline phrase", () => {
    const p = parseQuick("call mom ^next mon", TODAY, PROJECTS);
    expect(p.deadline).toBe("2026-11-09");
    expect(p.title).toBe("call mom");
  });

  it("flags an unreadable deadline token", () => {
    const p = parseQuick("call mom ^whenever", TODAY, PROJECTS);
    expect(p.deadline).toBe("");
    expect(p.chips[0].bad).toBe(true);
  });

  it("parses +today/+focus and reading/review kind flags", () => {
    expect(parseQuick("read this +today", TODAY, PROJECTS).focus).toBe(true);
    expect(parseQuick("read this +focus", TODAY, PROJECTS).focus).toBe(true);
    expect(parseQuick("read this +read", TODAY, PROJECTS).kind).toBe("reading");
    expect(parseQuick("read this +review", TODAY, PROJECTS).kind).toBe("review");
  });

  it("combines several tokens with the title", () => {
    const p = parseQuick("Ship the thing #warden !2 ^fri +today", TODAY, PROJECTS);
    expect(p.title).toBe("Ship the thing");
    expect(p.project).toBe("warden");
    expect(p.priority).toBe("2");
    expect(p.deadline).toBe("2026-11-06");
    expect(p.focus).toBe(true);
  });
});
