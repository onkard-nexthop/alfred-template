import { describe, expect, it } from "vitest";
import { dedupeTasks, stepId } from "./tasklist";

const task = (id: string, extra: Record<string, unknown> = {}) => ({ id, ...extra }) as { id: string } & Record<string, unknown>;

describe("dedupeTasks", () => {
  it("keeps the first occurrence of each id across groups", () => {
    const a = task("1");
    const b = task("2");
    const c = task("1");
    const d = task("3");
    expect(dedupeTasks([[a, b], [c, d]])).toEqual([[a, b], [d]]);
  });

  it("returns empty groups unchanged", () => {
    expect(dedupeTasks([[], []])).toEqual([[], []]);
  });
});

describe("stepId", () => {
  const ids = ["a", "b", "c"];

  it("returns the next id, wrapping at the end", () => {
    expect(stepId(ids, "a", 1)).toBe("b");
    expect(stepId(ids, "c", 1)).toBe("a");
  });

  it("returns the previous id, wrapping at the start", () => {
    expect(stepId(ids, "b", -1)).toBe("a");
    expect(stepId(ids, "a", -1)).toBe("c");
  });

  it("returns undefined when the id or the list is empty", () => {
    expect(stepId(ids, "nope", 1)).toBeUndefined();
    expect(stepId([], "a", 1)).toBeUndefined();
  });
});
