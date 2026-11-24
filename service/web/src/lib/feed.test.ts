import { describe, expect, it } from "vitest";
import { eventLine, originLabel } from "./feed";

function event(over: Partial<Parameters<typeof eventLine>[0]> = {}) {
  return {
    ts: "2026-11-03T10:00:00",
    kind: "task.update",
    target: "t1",
    actor: "web",
    summary: "status=done",
    family: "task",
    verb: "",
    title: "",
    link: "",
    is_task: true,
    ...over,
  };
}

describe("eventLine", () => {
  it("maps known actors to a readable name", () => {
    expect(eventLine(event({ actor: "loop", verb: "completed", title: "Ship the thing" }))).toBe("Alfred completed Ship the thing");
    expect(eventLine(event({ actor: "sweep", verb: "ran a sweep" }))).toBe("Sweep ran a sweep");
  });

  it("falls back to the raw actor when unknown", () => {
    expect(eventLine(event({ actor: "someone-else", verb: "did a thing" }))).toBe("someone-else did a thing");
  });

  it("falls back to the title alone, then the summary", () => {
    expect(eventLine(event({ actor: "web", verb: "", title: "A task" }))).toBe("You · A task");
    expect(eventLine(event({ actor: "web", verb: "", title: "", summary: "status=done" }))).toBe("status=done");
  });
});

describe("eventLine job ids", () => {
  const cases: [string, Partial<Parameters<typeof eventLine>[0]>, string][] = [
    ["kind plus 13-digit id", { actor: "loop", verb: "sweep", title: "sweep 1794604394460" }, "Alfred swept the board"],
    ["alfred prefix", { actor: "loop", verb: "note-review", title: "Alfred note-review 1794604394460" }, "Alfred reviewed notes"],
    ["bare id as title", { actor: "loop", verb: "ask", title: "1793826389655" }, "Alfred answered a prompt"],
    ["reporter", { actor: "loop", verb: "reporter", title: "reporter 1794604394460" }, "Alfred drafted the report"],
    ["apply", { actor: "apply", verb: "apply", title: "apply 1794604394460" }, "The applier applied edits"],
    ["9 digits kept", { actor: "loop", verb: "ran", title: "sweep 123456789" }, "Alfred ran sweep 123456789"],
    ["unknown kind, id dropped", { actor: "loop", verb: "ran", title: "mystery 1794604394460" }, "Alfred ran mystery"],
    ["task title untouched", { actor: "web", verb: "updated", title: "Fix build 2026" }, "You updated Fix build 2026"],
    ["summary id dropped", { actor: "loop", verb: "", title: "", summary: "job 1793826389655" }, "job"],
  ];
  it.each(cases)("%s", (_name, over, text) => {
    expect(eventLine(event(over))).toBe(text);
    expect(eventLine(event(over))).not.toMatch(/\d{10,}/);
  });
});

describe("originLabel", () => {
  it("maps known origins to words", () => {
    expect(originLabel("sweep")).toBe("the sweep");
    expect(originLabel("loop")).toBe("Alfred");
    expect(originLabel("ask")).toBe("a prompt");
    expect(originLabel("web")).toBe("the website");
  });

  it("falls back to the raw origin, or the given fallback when empty", () => {
    expect(originLabel("github")).toBe("github");
    expect(originLabel("", "unknown")).toBe("unknown");
  });
});
