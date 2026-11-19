import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NoteBox } from "@/components/NoteBox";
import { clearDraft } from "@/lib/noteDrafts";
import { routes } from "@/routes";

const task = {
  color: "", created: null, deadline: null, deprioritized: false, description_html: "<p>d</p>", error: null, file: "x.md",
  focus: false, history: [], id: "x", intro_raw: "d", kind: "task", links: [], log: [], meta: {}, overdue: false,
  pending: false, priority: null, project: "", project_name: "", queued: [], review: false, status: "open",
  title: "Fix it", title_html: "Fix it", updated: null,
};

function stubApi() {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        new Response(JSON.stringify(String(url).includes("/api/tasks/x") ? task : []), { headers: { "content-type": "application/json" } }),
      ),
    ),
  );
}

function open(state?: unknown) {
  const router = createMemoryRouter(routes, { initialEntries: [{ pathname: "/tasks/x", state }] });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

const note = () => screen.findByLabelText("Note");
const mq = (coarse: boolean) =>
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: coarse && q.includes("coarse"), media: q, addEventListener() {}, removeEventListener() {} }));

afterEach(() => {
  vi.unstubAllGlobals();
  for (const id of ["x", "a", "b"]) clearDraft(id);
});

describe("Task drawer note box", () => {
  it("is focused on open, on the task page and in the drawer over a page", async () => {
    stubApi();
    open();
    await waitFor(async () => expect(await note()).toHaveFocus());
  });

  it("is focused when opened with a background page", async () => {
    stubApi();
    open({ ids: ["x"], background: { pathname: "/board", search: "" } });
    await waitFor(async () => expect(await note()).toHaveFocus());
  });

  it("is not focused when the pointer is coarse", async () => {
    stubApi();
    mq(true);
    open();
    const field = await note();
    await new Promise((r) => setTimeout(r, 30));
    expect(field).not.toHaveFocus();
  });

  it("first Esc leaves the box and keeps the text, the second closes the drawer", async () => {
    stubApi();
    const router = open({ ids: ["x"], background: { pathname: "/people", search: "" } });
    const field = await note();
    await waitFor(() => expect(field).toHaveFocus());
    await userEvent.keyboard("abc");
    expect(field).toHaveValue("abc");
    await userEvent.keyboard("{Escape}");
    expect(field).not.toHaveFocus();
    expect(field).toHaveValue("abc");
    expect(router.state.location.pathname).toBe("/tasks/x");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(router.state.location.pathname).toBe("/people"));
  });

  it("s opens the deadline dialog after the first Esc", async () => {
    stubApi();
    open();
    const field = await note();
    await waitFor(() => expect(field).toHaveFocus());
    await userEvent.keyboard("{Escape}");
    await userEvent.keyboard("s");
    expect(await screen.findByText("Set the deadline")).toBeInTheDocument();
    expect(field).toHaveValue("");
  });

  it("typing s in the note box types a letter and opens nothing", async () => {
    stubApi();
    open();
    const field = await note();
    await waitFor(() => expect(field).toHaveFocus());
    await userEvent.keyboard("s");
    expect(field).toHaveValue("s");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });
});

describe("Task drawer key hints", () => {
  it("each hint names the key that answers it", async () => {
    stubApi();
    open();
    await note();
    const hints: [RegExp, string][] = [
      [/Set deadline/, "s"],
      [/Move to project/, "m"],
      [/^Archive/, "a"],
    ];
    for (const [name, key] of hints) expect(screen.getByRole("button", { name })).toHaveTextContent(`(${key})`);
    await userEvent.keyboard("{Escape}");
    const posts = () => (fetch as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls.filter(([, i]) => i?.method === "POST").map(([, i]) => String(i.body));
    // Done closes the drawer, so it comes last.
    for (const [button, tip, key, field] of [
      ["Add to today", "Add to today (f)", "f", '"field":"focus_today"'],
      ["Mark done", "Mark done (d)", "d", '"field":"status","value":"done"'],
    ]) {
      if (key === "d") {
        await userEvent.keyboard("m");
        expect(await screen.findByText("Move to a project")).toBeInTheDocument();
        await userEvent.keyboard("{Escape}");
        await waitFor(() => expect(screen.queryByText("Move to a project")).toBeNull());
      }
      act(() => screen.getByRole("button", { name: button }).focus());
      expect((await screen.findAllByText(tip)).length).toBeGreaterThan(0);
      act(() => screen.getByRole("button", { name: button }).blur());
      await userEvent.keyboard(key);
      await waitFor(() => expect(posts().some((b) => b.includes(field))).toBe(true));
    }
  });
});

describe("Note drafts", () => {
  it("keeps the text per task across ] and [, and drops it once the note is sent", async () => {
    sessionStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        const u = String(url);
        const body = init?.method === "POST" ? {} : u.includes("/api/tasks/a") ? { ...task, id: "a" } : u.includes("/api/tasks/b") ? { ...task, id: "b", title: "B" } : [];
        return Promise.resolve(new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } }));
      }),
    );
    const router = createMemoryRouter(routes, { initialEntries: [{ pathname: "/tasks/a", state: { ids: ["a", "b"], background: { pathname: "/people", search: "" } } }] });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );
    let field = await note();
    await waitFor(() => expect(field).toHaveFocus());
    await userEvent.keyboard("abc");
    await userEvent.keyboard("{Escape}");
    await userEvent.keyboard("]");
    await waitFor(() => expect(router.state.location.pathname).toBe("/tasks/b"));
    await waitFor(async () => expect(await note()).toHaveFocus());
    expect(await note()).toHaveValue("");
    await userEvent.keyboard("{Escape}[[");
    await waitFor(() => expect(router.state.location.pathname).toBe("/tasks/a"));
    field = await note();
    await waitFor(() => expect(field).toHaveFocus());
    expect(field).toHaveValue("abc");
    expect((field as HTMLTextAreaElement).selectionStart).toBe(3);
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    await waitFor(() => expect(field).toHaveValue(""));
    expect(sessionStorage.getItem("alfred.noteDraft.a")).toBeNull();
  });

  it("works when sessionStorage throws", async () => {
    stubApi();
    vi.stubGlobal("sessionStorage", { getItem: () => { throw new Error("off"); }, setItem: () => { throw new Error("off"); }, removeItem: () => { throw new Error("off"); } });
    open();
    const field = await note();
    await waitFor(() => expect(field).toHaveFocus());
    await userEvent.keyboard("hi");
    expect(field).toHaveValue("hi");
  });
});

function Opener() {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "o" && setShown(true);
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  return shown ? <NoteBox autoFocus onAdd={() => undefined} /> : <button>row</button>;
}

describe("NoteBox autofocus", () => {
  it("does not type the opening o into the box", async () => {
    render(<Opener />);
    screen.getByRole("button").focus();
    await userEvent.keyboard("o");
    const field = await screen.findByLabelText("Note");
    await waitFor(() => expect(field).toHaveFocus());
    expect(field).toHaveValue("");
    await act(async () => undefined);
  });
});
