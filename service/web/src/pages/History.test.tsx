import { describe, expect, it } from "vitest";
import { filterCommits } from "./History";

const COMMITS = [
  { sha: "abc1234", subject: "[loop] web: apply owner edit", auto: true },
  { sha: "def5678", subject: "[data] Rewrite the plan", auto: false },
  { sha: "ghi9012", subject: "[loop] sweep: 2 closed, 1 new", auto: true },
];

describe("filterCommits", () => {
  it("returns every commit with no filter", () => {
    expect(filterCommits(COMMITS, "", false)).toHaveLength(3);
  });

  it("matches the subject or sha, case-insensitively", () => {
    expect(filterCommits(COMMITS, "rewrite", false)).toEqual([COMMITS[1]]);
    expect(filterCommits(COMMITS, "DEF5678", false)).toEqual([COMMITS[1]]);
  });

  it("excludes automated commits when humanOnly is set", () => {
    expect(filterCommits(COMMITS, "", true)).toEqual([COMMITS[1]]);
  });

  it("combines the query and the human-only filter", () => {
    expect(filterCommits(COMMITS, "sweep", true)).toEqual([]);
    expect(filterCommits(COMMITS, "plan", true)).toEqual([COMMITS[1]]);
  });
});
