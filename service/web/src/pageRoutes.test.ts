import { describe, expect, it } from "vitest";
import { pageRoutes } from "./pageRoutes";

describe("Board view titles", () => {
  const handle = pageRoutes.find((r) => r.path === "/board")?.handle as { title: string; views: Record<string, string> };

  it("gives every Board tab but the default list its own title", () => {
    expect(handle.views).toEqual({
      projects: "Board · Projects",
      timeline: "Board · Timeline",
      reading: "Board · Reading",
      reviews: "Board · Review list",
    });
  });

  it("keeps each view title distinct from every page title", () => {
    const pages = pageRoutes.map((r) => (r.handle as { title?: string } | undefined)?.title);
    const all = [...pages, ...Object.values(handle.views)];
    expect(new Set(all).size).toBe(all.length);
  });
});
