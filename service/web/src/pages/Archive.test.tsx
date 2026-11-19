import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";
import type { components } from "@/api/schema";

// Sonner calls these on pointerdown; jsdom lacks them.
Element.prototype.setPointerCapture ||= () => undefined;
Element.prototype.releasePointerCapture ||= () => undefined;

type TaskSummary = components["schemas"]["TaskSummary"];

const mk = (id: string): TaskSummary => ({
  id,
  title: `Task ${id}`,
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
  status: "active",
  updated: null,
  created: null,
});

const A = mk("a");
const B = mk("b");
const HOME = {
  failed: [],
  focus: [],
  overdue: [],
  owner: "Alex",
  pending: [],
  proposals: [],
  ranked: [A, B],
  today: "2026-11-04",
  upcoming: { count: 0, days: [], horizon: 7, later: 0 },
  timeline: [],
  projects: [],
  reading: { review: [], rest: [], total: 0 },
  reviews: { rest: [], total: 0 },
};
const DETAIL = {
  ...A,
  description_html: "",
  error: null,
  file: "",
  history: [],
  intro_raw: "",
  links: [],
  log: [],
  meta: {},
  queued: [],
  title_html: A.title,
};

type Post = { url: string; body: unknown };
let posts: Post[] = [];

function responseFor(url: string) {
  if (url.includes("/api/home")) return HOME;
  if (url.includes("/api/projects")) return [];
  if (url.includes("/api/tasks/a")) return DETAIL;
  if (url.includes("/api/status")) return { agent: "alfred", version: "0", online: true, applier: "running", asks: 0 };
  if (url.includes("/api/bulk")) return { made: [{ id: "a", intent_id: "i1" }], failed: [] };
  return {};
}

beforeEach(() => {
  posts = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (init?.method === "POST") posts.push({ url, body: JSON.parse(String(init.body ?? "null")) });
      return Promise.resolve(new Response(JSON.stringify(responseFor(url))));
    }),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  toast.dismiss();
});

function mount(path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const bulkPosts = () => posts.filter((p) => p.url.includes("/api/bulk")).map((p) => p.body);
const archiveBody = (ids: string[]) => ({ ids, field: "status", value: "archived", bases: {} });

describe("archiving", () => {
  it("the row button queues status=archived for that task", async () => {
    mount();
    const row = (await screen.findByText("Task a")).closest("[role='listitem']") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(bulkPosts()).toEqual([archiveBody(["a"])]));
  });

  it("the a key archives the cursor row", async () => {
    mount();
    await screen.findByText("Task a");
    await userEvent.keyboard("j");
    await userEvent.keyboard("j");
    await userEvent.keyboard("a");
    await waitFor(() => expect(bulkPosts()).toEqual([archiveBody(["b"])]));
  });

  it("the a key does nothing with no cursor row", async () => {
    mount();
    await screen.findByText("Task a");
    await userEvent.keyboard("a");
    expect(bulkPosts()).toEqual([]);
  });

  it("the a key is ignored while typing in a field", async () => {
    mount();
    await screen.findByText("Task a");
    await userEvent.keyboard("j");
    const input = document.createElement("input");
    document.body.append(input);
    input.focus();
    await userEvent.keyboard("a");
    expect(bulkPosts()).toEqual([]);
    input.remove();
  });

  it("the a key archives the whole selection, and the bulk bar button does too", async () => {
    mount();
    await screen.findByText("Task a");
    await userEvent.keyboard("j");
    await userEvent.keyboard("x");
    await userEvent.keyboard("j");
    await userEvent.keyboard("x");
    await userEvent.keyboard("a");
    await waitFor(() => expect(bulkPosts()).toEqual([archiveBody(["a", "b"])]));

    posts = [];
    await userEvent.keyboard("k");
    await userEvent.keyboard("x");
    await userEvent.click(within(await screen.findByRole("toolbar", { name: "Bulk actions" })).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(bulkPosts()).toEqual([archiveBody(["a"])]));
  });

  it("the toast offers Undo, which queues active with base archived", async () => {
    mount();
    const row = (await screen.findByText("Task a")).closest("[role='listitem']") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Archive" }));
    await userEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(bulkPosts()).toEqual([archiveBody(["a"]), { ids: ["a"], field: "status", value: "active", bases: { a: "archived" } }]),
    );
  });
});

describe("the task drawer", () => {
  it("has an Archive button that queues status=archived", async () => {
    mount("/tasks/a");
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(await within(dialog).findByRole("button", { name: /^Archive/ }));
    await waitFor(() => expect(bulkPosts()).toEqual([archiveBody(["a"])]));
  });
});
