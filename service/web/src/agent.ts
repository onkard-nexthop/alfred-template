import {
  BookOpen,
  CalendarClock,
  Folder,
  GitCommitHorizontal,
  LayoutGrid,
  ListTodo,
  Sun,
  Users,
  type LucideIcon,
} from "lucide-react";

export interface AgentPage {
  /** Keys as shown in the UI, for example "g h". The second token is the g key. */
  keys: string;
  label: string;
  to: string;
  icon: LucideIcon;
  /** Other path prefixes that keep this page active, for example a detail route. */
  alsoActive?: string[];
}

export interface KeySection {
  title: string;
  rows: [string, string][];
}

/*
 * Glossary. One name per concept, on every page.
 *   task         One thing to do. Lives as a Markdown file. Has a status, a kind and a Log.
 *   project      A named group of tasks, with its own notes page.
 *   person       Someone who comes up in the work. Has a note, not a task.
 *   focus        A task flagged for today ("Make progress today"). Distinct from priority.
 *   ranked       Tasks in a deliberate order, by priority. "Unranked" has no priority.
 *   deprioritized A task set aside on purpose. Still active, just out of the way.
 *   deadline     The date a task is due.
 *   kind         What a task is: an ordinary task, a reading-list item, or a review item.
 *   review list  Reading- or review-kind tasks flagged for a closer look. A task property.
 *   Review       The separate inbox of proposals and failed edits waiting on a decision.
 *     Keep these two apart: "review list" is a task flag, "Review" is the page.
 *   intent       One queued edit. Pending until the apply-loop writes it, or it fails.
 *   proposal     An edit Alfred is unsure of. Waits on the Review page for a yes or no.
 *   ask          A free-text prompt sent with "Tell Alfred". Answered asynchronously.
 *   sweep        A full check of every connected source, on demand or on schedule.
 *   the Log      The dated history on a task, a project, a person, or a day.
 */

/** The one file that says which agent this is. The shell reads it. */
export const agent = {
  id: "alfred",
  name: "Alfred",
  logo: "/favicon.svg",
  /** One line for a first visit. The shell adds "Press ? for shortcuts." on devices with a keyboard. */
  hint: "Add tasks, or tell Alfred what to track.",
  /** The word after the count in the sidebar status line. */
  asksLabel: "waiting",
  /** The tooltip on the count in the sidebar status line. Say exactly what the count holds. */
  asksTooltip: "Edits and Tell Alfred prompts waiting for Alfred",
  /** The endpoint behind the CheckNow button: a POST with an empty JSON body that asks the agent to look now. */
  checkNowEndpoint: "/api/sweep",
  /** The tooltip on the top-bar search button, without the key. */
  searchLabel: "Search pages, tasks, projects and people",
  pages: [
    { keys: "g h", label: "Today", to: "/", icon: Sun },
    { keys: "g b", label: "Board", to: "/board", icon: LayoutGrid, alsoActive: ["/tasks/"] },
    { keys: "g r", label: "Reading", to: "/board?view=reading", icon: BookOpen },
    { keys: "g p", label: "Projects", to: "/projects", icon: Folder, alsoActive: ["/projects/"] },
    { keys: "g e", label: "People", to: "/people", icon: Users, alsoActive: ["/people/"] },
    { keys: "g l", label: "Log", to: "/log", icon: CalendarClock, alsoActive: ["/log/"] },
    { keys: "g v", label: "Review", to: "/review", icon: ListTodo },
    { keys: "g c", label: "Commits", to: "/history", icon: GitCommitHorizontal },
  ] satisfies AgentPage[],
  keySections: [
    {
      title: "Alfred",
      rows: [
        ["n", "New task (on a Project page, in that project)"],
        ["n", "New project on Projects, new person on People"],
        ["t", "Tell Alfred"],
        ["d", "Mark done"],
        ["f", "Toggle focus today"],
        ["s", "Set deadline"],
        ["m", "Move to project"],
        ["a", "Archive"],
        ["x", "Select"],
        ["e", "Open task"],
        ["Esc", "Clear the selection, then the cursor"],
        ["a", "Review: accept"],
        ["r", "Review: reject"],
      ],
    },
    {
      title: "Task drawer",
      rows: [
        ["d", "Mark done"],
        ["f", "Toggle focus today"],
        ["s", "Set deadline"],
        ["m", "Move to project"],
        ["a", "Archive"],
        ["[", "Previous item"],
        ["]", "Next item"],
        ["Esc", "Leaves the note box"],
      ],
    },
  ] satisfies KeySection[],
};
