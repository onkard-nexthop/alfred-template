import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { absolute, ago, compact, relative } from "./format";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-03T12:00:00Z"));
});
afterEach(() => vi.useRealTimers());

describe("relative time", () => {
  it("reads minutes, hours and days from an ISO string", () => {
    expect(relative("2026-11-03T11:55:00Z")).toBe("5m ago");
    expect(relative("2026-11-03T01:00:00Z")).toBe("11h ago");
    expect(relative("2026-10-31T12:00:00Z")).toBe("3d ago");
  });
  it("reads unix seconds", () => {
    expect(relative(Date.parse("2026-11-03T11:00:00Z") / 1000)).toBe("1h ago");
  });
  it("says just now under a minute and unknown for nothing", () => {
    expect(relative("2026-11-03T11:59:40Z")).toBe("just now");
    expect(relative(null)).toBe("unknown");
    expect(relative("not a date")).toBe("unknown");
  });
  it("gives an absolute time for the tooltip", () => {
    expect(absolute("2026-11-03T11:55:00Z")).toMatch(/2026/);
    expect(absolute(null)).toBe("unknown time");
  });
  it("keeps the short helpers", () => {
    expect(ago("2026-11-03T09:00:00Z")).toBe("3h");
    expect(compact(17300)).toBe("17.3k");
    expect(compact(950)).toBe("950");
  });
});
