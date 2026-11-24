import { describe, expect, it } from "vitest";
import { dayLabel } from "./dayLabel";

const now = new Date(2026, 10, 3, 15, 0, 0); // Tue, Nov 3, 2026, local time

describe("dayLabel", () => {
  it("says Today and Yesterday on the local calendar day", () => {
    expect(dayLabel(new Date(2026, 10, 3, 0, 5).toISOString(), now)).toBe("Today");
    expect(dayLabel(new Date(2026, 10, 3, 23, 59).toISOString(), now)).toBe("Today");
    expect(dayLabel(new Date(2026, 10, 2, 23, 59).toISOString(), now)).toBe("Yesterday");
    expect(dayLabel("2026-11-03", now)).toBe("Today");
    expect(dayLabel("2026-11-02", now)).toBe("Yesterday");
  });

  it("names older days with the weekday, month and day", () => {
    expect(dayLabel("2026-10-27", now)).toBe("Tue, Oct 27");
    expect(dayLabel(new Date(2026, 0, 5, 12).toISOString(), now)).toBe("Mon, Jan 5");
  });

  it("adds the year only when it is not the current year", () => {
    expect(dayLabel("2025-11-03", now)).toBe("Mon, Nov 3, 2025");
    expect(dayLabel("2026-12-25", now)).toBe("Fri, Dec 25");
  });

  it("handles a day change at midnight and bad input", () => {
    const justAfter = new Date(2026, 10, 4, 0, 1);
    expect(dayLabel(new Date(2026, 10, 3, 23, 58).toISOString(), justAfter)).toBe("Yesterday");
    expect(dayLabel("nope", now)).toBe("Unknown date");
    expect(dayLabel(null, now)).toBe("Unknown date");
  });
});
