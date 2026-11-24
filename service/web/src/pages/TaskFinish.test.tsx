import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";

const mkTask = (id: string) => ({
  color: "", created: null, deadline: null, deprioritized: false, description_html: "<p>d</p>", error: null, file: `${id}.md`,
  focus: false, history: [], id, intro_raw: "d", kind: "task", links: [], log: [], meta: {}, overdue: false,
  pending: false, priority: null, project: "", project_name: "", queued: [], review: false, status: "open",
  title: `Task ${id}`, title_html: `Task ${id}`, updated: null,
});

const calls: { url: string; method: string }[] = [];
function stubApi() {
  calls.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      calls.push({ url: String(url), method: init?.method ?? "GET" });
      const m = /\/api\/tasks\/([a-z]+)$/.exec(String(url));
      const body = m ? mkTask(m[1]) : (init?.method ?? "GET") === "GET" ? [] : { ok: true };
      return Promise.resolve(new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } }));
    }),
  );
}

function open(id: string) {
  const state = { ids: ["a", "b", "c"], background: { pathname: "/board", search: "" } };
  const router = createMemoryRouter(routes, { initialEntries: [{ pathname: `/tasks/${id}`, state }] });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

const landed = (router: ReturnType<typeof open>) => (router.state.location.state as { restoreCursorId?: string } | null)?.restoreCursorId;

afterEach(() => vi.unstubAllGlobals());

describe("Done or archive in the drawer closes it and aims the cursor at the next task", () => {
  it.each([
    ["d", "b", "c"],
    ["a", "a", "b"],
    ["d", "c", "b"],
    ["a", "c", "b"],
  ])("key %s on task %s lands on %s", async (key, from, to) => {
    stubApi();
    const router = open(from);
    await screen.findByRole("dialog");
    await screen.findByText(`Task ${from}`);
    await act(async () => {
      await userEvent.keyboard("{Escape}");
    });
    await act(async () => {
      await userEvent.keyboard(key);
    });
    await waitFor(() => expect(router.state.location.pathname).toBe("/board"));
    expect(landed(router)).toBe(to);
    expect(calls.some((c) => c.method !== "GET")).toBe(true);
  });

  it("the buttons do the same", async () => {
    stubApi();
    const router = open("b");
    await userEvent.click(await screen.findByRole("button", { name: "Mark done" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/board"));
    expect(landed(router)).toBe("c");
  });

  it("marking a done task not done keeps the drawer open", async () => {
    const done = { ...mkTask("b"), status: "done" };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(/\/api\/tasks\/b$/.test(String(url)) ? done : []), { headers: { "content-type": "application/json" } }))),
    );
    const router = open("b");
    await userEvent.click(await screen.findByRole("button", { name: "Mark not done" }));
    expect(router.state.location.pathname).toBe("/tasks/b");
  });
});
