import { describe, expect, it } from "vitest";
import { agent } from "@/agent";

const rows = agent.keySections.flatMap((s) => s.rows);
const label = (key: string) => rows.filter(([k]) => k === key).map(([, l]) => l);

describe("shortcut sheet", () => {
  it("splits Review into accept and reject, with no combined row", () => {
    expect(rows.some(([k]) => k === "a r")).toBe(false);
    expect(label("a")).toEqual(expect.arrayContaining(["Archive", "Review: accept"]));
    expect(label("r")).toEqual(["Review: reject"]);
  });

  it("names e as Open task and lists the per-page n", () => {
    expect(label("e")).toEqual(["Open task"]);
    expect(label("n").join(" ")).toMatch(/Project page, in that project/);
    expect(label("n").join(" ")).toMatch(/New project on Projects/);
    expect(label("Esc")).toEqual(["Clear the selection, then the cursor", "Leaves the note box"]);
  });

  it("lists the drawer keys under Task drawer", () => {
    const drawer = agent.keySections.find((s) => s.title === "Task drawer")?.rows.map(([k]) => k);
    expect(drawer).toEqual(["d", "f", "s", "m", "a", "[", "]", "Esc"]);
    expect(label("[")).toEqual(["Previous item"]);
    expect(label("]")).toEqual(["Next item"]);
  });
});
