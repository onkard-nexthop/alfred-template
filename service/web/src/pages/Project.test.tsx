import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];
const mk = (id: string, extra: Partial<TaskSummary> = {}): TaskSummary => ({
  id, title: `Task ${id}`, color: "indigo", deadline: null, deprioritized: false, focus: false, kind: "task",
  overdue: false, pending: false, priority: null, project: "alpha", project_name: "ALPHA", review: false, status: "active",
  updated: null, created: null, ...extra,
});

let detail: { tasks: TaskSummary[]; side: TaskSummary[] };
const stats = { open: 2, overdue: 0, focus: 0, ranked: 0, side: 1 };

function responseFor(url: string) {
  if (url.endsWith("/api/projects/alpha"))
    return { slug: "alpha", name: "ALPHA", status: "active", color: "indigo", html: "", error: null, meta: {}, ...detail };
  if (url.endsWith("/api/projects"))
    return [
      { slug: "alpha", name: "ALPHA", status: "active", color: "indigo", stats },
      { slug: "old", name: "Old one", status: "paused", color: "amber", stats: { ...stats, open: 0, side: 0 } },
    ];
  if (url.includes("/api/status")) return { agent: "alfred", version: "0", online: true, applier: "running", asks: 0 };
  return {};
}

beforeEach(() => {
  detail = { tasks: [mk("a"), mk("b")], side: [mk("r1", { kind: "reading" })] };
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(responseFor(url))))));
});
afterEach(() => vi.unstubAllGlobals());

function mount(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe("Project page", () => {
  it("counts tasks only under Open tasks and lists reviews and reading apart", async () => {
    mount("/projects/alpha");
    const open = await screen.findByRole("list", { name: "Open tasks" });
    expect(within(open).getAllByRole("listitem")).toHaveLength(2);
    const heading = screen.getByRole("heading", { name: /Open tasks/ });
    expect(heading).toHaveTextContent("Open tasks 2");
    const side = screen.getByRole("list", { name: "Reviews and reading" });
    expect(within(side).getByText("Task r1")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Reviews and reading/ })).toHaveTextContent("Reviews and reading 1");
  });

  it("omits the section when there are none", async () => {
    detail = { tasks: [mk("a")], side: [] };
    mount("/projects/alpha");
    await screen.findByRole("list", { name: "Open tasks" });
    expect(screen.queryByRole("heading", { name: /Reviews and reading/ })).toBeNull();
  });

  it("j moves the cursor onto the first task and n opens QuickAdd in the project", async () => {
    mount("/projects/alpha");
    const open = await screen.findByRole("list", { name: "Open tasks" });
    await userEvent.keyboard("j");
    expect(within(open).getAllByRole("listitem")[0]).toHaveAttribute("data-cursor", "true");
    await userEvent.keyboard("n");
    expect(await screen.findByText("In ALPHA.")).toBeInTheDocument();
  });
});

describe("Projects card", () => {
  it("adds a muted review/read count after the open count", async () => {
    mount("/projects");
    expect(await screen.findByText(/1 to review\/read/)).toBeInTheDocument();
    expect(screen.getByText("open", { exact: false })).toBeInTheDocument();
  });

  it("j reaches a paused project too", async () => {
    mount("/projects");
    await screen.findByText(/1 to review\/read/);
    await userEvent.keyboard("jj");
    const card = (await screen.findByText("Old one")).closest("a");
    expect(card).toHaveAttribute("data-cursor", "true");
  });

  it("paints each card's dot with the project hue", async () => {
    mount("/projects");
    const card = (await screen.findByText("ALPHA")).closest("a")!;
    const dot = card.querySelector("span[aria-hidden]") as HTMLElement;
    expect(dot.style.backgroundColor).toBe("rgb(99, 102, 241)");
  });
});
