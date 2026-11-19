import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];

const TASK: TaskSummary = {
  id: "write-the-thing",
  title: "Write the thing",
  color: "",
  deadline: null,
  deprioritized: false,
  focus: false,
  kind: "task",
  overdue: false,
  pending: false,
  priority: null,
  project: "",
  project_name: "",
  review: false,
  status: "open",
  updated: null,
  created: null,
};

type Group = { key?: string; label?: string; name?: string; slug?: string; tasks: (typeof TASK)[] };
const mk = (id: string, extra: Partial<typeof TASK> = {}) => ({ ...TASK, id, title: `Task ${id}`, ...extra });

const HOME = {
  failed: [],
  focus: [] as TaskSummary[],
  overdue: [] as TaskSummary[],
  owner: "Alex",
  pending: [],
  proposals: [],
  ranked: [TASK],
  today: "2026-11-04",
  upcoming: { count: 0, days: [], horizon: 7, later: 0 },
  timeline: [] as Group[],
  projects: [] as Group[],
  reading: { review: [] as (typeof TASK)[], rest: [] as (typeof TASK)[], total: 0 },
  reviews: { rest: [] as (typeof TASK)[], total: 0 },
};

const TASK_DETAIL = {
  ...TASK,
  description_html: "",
  error: null,
  file: "",
  history: [],
  intro_raw: "",
  links: [],
  log: [],
  meta: {},
  queued: [],
  title_html: TASK.title,
};

type Home = Omit<typeof HOME, "pending" | "reading" | "reviews"> & {
  reading: typeof HOME.reading;
  reviews: typeof HOME.reviews;
  pending: { intent_id: string; op: string; target: string; target_title: string; desc: string; ts: string | null }[];
};
let home: Home = HOME;

function responseFor(url: string) {
  if (url.includes("/api/home")) return home;
  if (url.includes("/api/projects")) return [];
  if (url.includes(`/api/tasks/${TASK.id}`)) return TASK_DETAIL;
  if (url.includes("/api/status")) return { agent: "alfred", version: "0", online: true, applier: "running", asks: 0 };
  return {};
}

beforeEach(() => {
  home = HOME;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(responseFor(url))))),
  );
});
afterEach(() => vi.unstubAllGlobals());

function mount(path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const LIST_NAME = "Unranked and ranked";

describe("clicking a task title", () => {
  it("opens the task drawer, with the list still visible behind it", async () => {
    mount();
    const list = await screen.findByRole("list", { name: LIST_NAME });
    await userEvent.click(within(list).getByText(TASK.title));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(TASK.title)).toBeInTheDocument();
    // The drawer is an overlay: the Today list stays mounted behind it (Radix marks it
    // aria-hidden while the dialog is open, so look past that to confirm it's still there).
    expect(screen.getByRole("list", { name: LIST_NAME, hidden: true })).toBeInTheDocument();
  });

  it("closing the drawer returns to Today with the task still in the list", async () => {
    mount();
    const list = await screen.findByRole("list", { name: LIST_NAME });
    await userEvent.click(within(list).getByText(TASK.title));
    const dialog = await screen.findByRole("dialog");

    await userEvent.click(within(dialog).getByRole("button", { name: /close/i }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await screen.findByRole("list", { name: LIST_NAME })).toBeInTheDocument();
    expect(screen.getByText(TASK.title)).toBeInTheDocument();
  });
});

describe("Being written", () => {
  it("names the task, shows the age, and never says unknown", async () => {
    const ago = (ms: number) => new Date(Date.now() - ms).toISOString();
    home = {
      ...HOME,
      pending: [
        { intent_id: "i1", op: "task.update", target: "t1", target_title: "Fix the login timeout",
          desc: "deadline \u2192 2026-02-01", ts: ago(5 * 60_000 + 5_000) },
        { intent_id: "i2", op: "rank.set", target: "", target_title: "",
          desc: "reorder 3 tasks", ts: ago(5 * 60_000 + 5_000) },
      ],
    };
    mount();
    const heading = await screen.findByText("Being written");
    const rows = within(heading.parentElement as HTMLElement).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Fix the login timeout: deadline \u2192 2026-02-01\u00b7 5m ago");
    expect(rows[1]).toHaveTextContent("reorder 3 tasks\u00b7 5m ago");
    expect(rows[1].textContent).not.toMatch(/^[^:]+:/);
    for (const r of rows) expect(r.textContent).not.toContain("unknown");
  });
});

const listNames = () => screen.getAllByRole("list").map((l) => l.getAttribute("aria-label"));

describe("the merged main column", () => {
  it("shows dated tasks in the timeline with a project chip", async () => {
    const t = mk("a", { deadline: "2026-11-20", project: "work", project_name: "Work" });
    home = { ...HOME, ranked: [], timeline: [{ key: "next", label: "Next week", tasks: [t] }] };
    mount();
    const list = await screen.findByRole("list", { name: "Timeline: Next week" });
    expect(within(list).getByText("Task a")).toBeInTheDocument();
    expect(within(list).getByText("Work")).toBeInTheDocument();
  });

  it("groups undated tasks by project, links each heading, and puts No project last", async () => {
    home = {
      ...HOME,
      ranked: [],
      projects: [
        { name: "unassigned", slug: "unassigned", tasks: [mk("n")] },
        { name: "Work", slug: "work", tasks: [mk("w", { project: "work", project_name: "Work" })] },
        { name: "Home", slug: "home", tasks: [mk("h", { project: "home", project_name: "Home" })] },
      ],
    };
    mount();
    await screen.findByText("Task w");
    const heads = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(heads).toEqual(["Work", "Home", "No project"]);
    expect(screen.getByRole("link", { name: "Work" })).toHaveAttribute("href", "/projects/work");
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/projects/home");
    expect(screen.queryByRole("link", { name: "No project" })).toBeNull();
  });

  it("shows a task once when it is overdue, in focus and dated", async () => {
    const t = mk("dup", { deadline: "2026-11-01", focus: true, overdue: true });
    home = {
      ...HOME,
      ranked: [t],
      overdue: [t],
      focus: [t],
      timeline: [{ key: "overdue", label: "Overdue", tasks: [t] }],
      projects: [{ name: "Work", slug: "work", tasks: [t] }],
    };
    mount();
    await screen.findByText("Task dup");
    expect(screen.getAllByText("Task dup")).toHaveLength(1);
    expect(screen.getByRole("list", { name: "Overdue" })).toBeInTheDocument();
    expect(listNames()).not.toContain("Timeline: Overdue");
  });

  it("moves the cursor with j and k through every section", async () => {
    home = {
      ...HOME,
      ranked: [mk("r")],
      timeline: [{ key: "week", label: "Later this week", tasks: [mk("t", { deadline: "2026-11-06" })] }],
      projects: [{ name: "Work", slug: "work", tasks: [mk("p")] }],
    };
    mount();
    await screen.findByText("Task p");
    const cursorTitle = () => document.querySelector('[data-cursor="true"]')?.textContent ?? "";
    await userEvent.keyboard("j");
    expect(cursorTitle()).toContain("Task r");
    await userEvent.keyboard("j");
    expect(cursorTitle()).toContain("Task t");
    await userEvent.keyboard("j");
    expect(cursorTitle()).toContain("Task p");
    await userEvent.keyboard("k");
    expect(cursorTitle()).toContain("Task t");
  });
});

describe("the side channel", () => {
  const many = (n: number, kind: string) => Array.from({ length: n }, (_, i) => mk(`${kind}${i}`, { kind }));

  it("lists reviews and reading outside the main rows", async () => {
    const rv = mk("rv", { kind: "review", deadline: "2026-11-09" });
    const rd = mk("rd", { kind: "reading", created: "2026-11-01" });
    home = { ...HOME, reviews: { rest: [rv], total: 1 }, reading: { review: [], rest: [rd], total: 1 } };
    mount();
    const reviews = await screen.findByRole("list", { name: "Reviews" });
    expect(within(reviews).getByText("Task rv")).toBeInTheDocument();
    expect(within(reviews).getByText("Nov 9")).toHaveAttribute("title", expect.stringMatching(/^Due .*Nov 9/));
    const reading = screen.getByRole("list", { name: "Reading" });
    expect(within(reading).getByText("Nov 1")).toHaveAttribute("title", expect.stringMatching(/^Added .*Nov 1/));
    expect(screen.queryByRole("list", { name: "Overdue" })).toBeNull();
  });

  it("caps a list at 8 and expands with Show all N", async () => {
    home = { ...HOME, reading: { review: [], rest: many(11, "reading"), total: 11 } };
    mount();
    const list = await screen.findByRole("list", { name: "Reading" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(8);
    await userEvent.click(screen.getByRole("button", { name: "Show all 11" }));
    expect(within(screen.getByRole("list", { name: "Reading" })).getAllByRole("listitem")).toHaveLength(11);
    expect(screen.queryByRole("button", { name: "Show all 11" })).toBeNull();
  });

  it("shows no Show all button for a short list and omits empty lists", async () => {
    home = { ...HOME, reading: { review: [], rest: many(3, "reading"), total: 3 } };
    mount();
    await screen.findByRole("list", { name: "Reading" });
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
    expect(screen.queryByRole("list", { name: "Reviews" })).toBeNull();
  });
});
