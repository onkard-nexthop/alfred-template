import { describe, expect, it } from "vitest";
import { addDays, dueChip, iso, niceDate, parseWhen } from "./dates";

// A fixed Wednesday, so weekday math is deterministic.
const TODAY = new Date(2026, 10, 4); // 2026-11-04

describe("parseWhen", () => {
  it("parses empty as clearing the deadline", () => {
    expect(parseWhen("", TODAY)).toBe("");
    expect(parseWhen("   ", TODAY)).toBe("");
  });

  it("parses relative words", () => {
    expect(parseWhen("today", TODAY)).toBe("2026-11-04");
    expect(parseWhen("tomorrow", TODAY)).toBe("2026-11-05");
    expect(parseWhen("yesterday", TODAY)).toBe("2026-11-03");
  });

  it("parses +N units", () => {
    expect(parseWhen("+3d", TODAY)).toBe(iso(addDays(TODAY, 3)));
    expect(parseWhen("1w", TODAY)).toBe(iso(addDays(TODAY, 7)));
    expect(parseWhen("in 2 weeks", TODAY)).toBe(iso(addDays(TODAY, 14)));
  });

  it("parses weekday names, including abbreviations", () => {
    // Wed -> next Fri is 2 days away.
    expect(parseWhen("fri", TODAY)).toBe(iso(addDays(TODAY, 2)));
    expect(parseWhen("friday", TODAY)).toBe(iso(addDays(TODAY, 2)));
    // Naming today's own weekday means next week's occurrence.
    expect(parseWhen("wed", TODAY)).toBe(iso(addDays(TODAY, 7)));
  });

  it("parses next <weekday> and next week", () => {
    expect(parseWhen("next mon", TODAY)).toBe("2026-11-09");
    expect(parseWhen("next week", TODAY)).toBe("2026-11-09");
  });

  it("parses eow and eom", () => {
    expect(parseWhen("eow", TODAY)).toBe("2026-11-06");
    expect(parseWhen("eom", TODAY)).toBe("2026-11-30");
  });

  it("parses month-day phrases, rolling to next year if past", () => {
    expect(parseWhen("oct 20", TODAY)).toBe("2027-10-20");
    expect(parseWhen("dec 25", TODAY)).toBe("2026-12-25");
    expect(parseWhen("20 oct", TODAY)).toBe("2027-10-20");
  });

  it("parses an explicit ISO date", () => {
    expect(parseWhen("2026-12-01", TODAY)).toBe("2026-12-01");
  });

  it("returns null for unreadable text", () => {
    expect(parseWhen("whenever", TODAY)).toBeNull();
    expect(parseWhen("feb 31", TODAY)).toBeNull();
  });
});

describe("niceDate", () => {
  it("omits the year when it matches today's", () => {
    expect(niceDate("2026-11-05", TODAY)).toBe("Thu, Nov 5");
  });

  it("includes the year when it differs", () => {
    expect(niceDate("2027-01-02", TODAY)).toBe("Sat, Jan 2, 2027");
  });
});

describe("dueChip", () => {
  it("returns null with no deadline", () => {
    expect(dueChip("", TODAY)).toBeNull();
  });

  it("marks overdue, today, tomorrow, this week and later", () => {
    expect(dueChip("2026-11-03", TODAY)).toEqual({ cls: "overdue", label: "Yesterday" });
    expect(dueChip("2026-11-01", TODAY)).toEqual({ cls: "overdue", label: "3d overdue" });
    expect(dueChip("2026-11-04", TODAY)).toEqual({ cls: "today", label: "Today" });
    expect(dueChip("2026-11-05", TODAY)).toEqual({ cls: "soon", label: "Tomorrow" });
    expect(dueChip("2026-11-08", TODAY)).toEqual({ cls: "week", label: "Sun" });
    expect(dueChip("2026-12-01", TODAY)).toEqual({ cls: "later", label: "Dec 1" });
  });
});
