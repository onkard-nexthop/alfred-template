import type { components } from "@/api/schema";

type Event = components["schemas"]["Event"];

const ACTOR_LABEL: Record<string, string> = {
  web: "You",
  loop: "Alfred",
  sweep: "Sweep",
  ask: "Alfred",
  applier: "The applier",
  apply: "The applier",
};

/** Who an intent or proposal came from, in words: "the sweep", "Alfred", "a prompt", "the website". */
export function originLabel(origin: string, fallback = "the sweep"): string {
  const labels: Record<string, string> = { sweep: "the sweep", loop: "Alfred", ask: "a prompt", web: "the website" };
  return labels[origin] || origin || fallback;
}

/** Loop job kinds, as a phrase that follows the actor. */
const KIND_PHRASE: Record<string, string> = {
  sweep: "swept the board",
  "note-review": "reviewed notes",
  ask: "answered a prompt",
  reporter: "drafted the report",
  apply: "applied edits",
};

const TRAILING_ID = /\s*\b\d{10,}$/;

/** One readable line for a feed/event-log entry: "<Actor> <verb> <title>", falling back to the summary. */
export function eventLine(e: Event): string {
  const actor = ACTOR_LABEL[e.actor] ?? e.actor ?? "Someone";
  const verb = e.verb?.trim();
  const rawTitle = e.title?.trim() ?? "";
  const title = rawTitle.replace(TRAILING_ID, "").trim();
  const kind = (title || verb || "").toLowerCase().replace(/^alfred\s+/, "");
  const phrase = KIND_PHRASE[kind];
  if (phrase && (title !== rawTitle || !title)) return `${actor === "Sweep" ? "Alfred" : actor} ${phrase}`;
  if (verb && title) return `${actor} ${verb} ${title}`;
  if (verb) return `${actor} ${verb}`;
  if (title) return `${actor} · ${title}`;
  return (e.summary || "").replace(TRAILING_ID, "").trim() || `${actor} made a change`;
}
