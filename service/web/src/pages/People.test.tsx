import { describe, expect, it } from "vitest";
import { filterPeople } from "./People";

const PEOPLE = [
  { name: "Sam Patel", role: "Engineer", org: "Platform" },
  { name: "Dana Reyes", role: "PM", org: "Growth" },
  { name: "Lee Kim", role: "Designer", org: "Platform" },
];

describe("filterPeople", () => {
  it("returns everyone for an empty query", () => {
    expect(filterPeople(PEOPLE, "")).toHaveLength(3);
    expect(filterPeople(PEOPLE, "   ")).toHaveLength(3);
  });

  it("matches by name, role or org, case-insensitively", () => {
    expect(filterPeople(PEOPLE, "sam")).toEqual([PEOPLE[0]]);
    expect(filterPeople(PEOPLE, "ENGINEER")).toEqual([PEOPLE[0]]);
    expect(filterPeople(PEOPLE, "platform")).toEqual([PEOPLE[0], PEOPLE[2]]);
  });

  it("returns nothing when no one matches", () => {
    expect(filterPeople(PEOPLE, "nope")).toEqual([]);
  });
});
