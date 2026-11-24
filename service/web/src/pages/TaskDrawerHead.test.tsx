import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";

const task = {
  color: "", created: null, deadline: null, deprioritized: false, description_html: "<p>d</p>", error: null, file: "x.md",
  focus: false, history: [], id: "x", intro_raw: "d", kind: "task", links: [], log: [], meta: {}, overdue: false,
  pending: false, priority: null, project: "", project_name: "", queued: [], review: false, status: "open",
  title: "Fix it", title_html: "Fix it", updated: null,
};

function open() {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(new Response(JSON.stringify(String(url).includes("/api/tasks/x") ? task : []), { headers: { "content-type": "application/json" } })),
    ),
  );
  const router = createMemoryRouter(routes, { initialEntries: ["/tasks/x"] });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Task drawer header", () => {
  it("keeps the title and the action row in a fixed region above a scrolling body", async () => {
    open();
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(dialog.querySelector("[data-drawer-head]")).not.toBeNull());
    const head = dialog.querySelector("[data-drawer-head]")!;
    const body = dialog.querySelector("[data-drawer-body]")!;
    expect(dialog.className).toContain("overflow-hidden");
    expect(head.className).toContain("shrink-0");
    expect(head.className).toContain("bg-background");
    // A z-index here would paint over the Close X, which sits after the header in the dialog.
    expect(head.className).not.toMatch(/\bz-/);
    expect(body.className).toContain("overflow-y-auto");
    expect(body.className).toContain("min-h-0");
    expect(head.contains(screen.getByText("Fix it"))).toBe(true);
    for (const name of [/Mark done/, /Add to today/, /Set deadline/, /Move to project/, /Archive/]) {
      expect(head.contains(screen.getByRole("button", { name }))).toBe(true);
    }
    expect(body.contains(screen.getByLabelText("Note"))).toBe(true);
  });

  it("shows the border and shadow only after the body scrolls", async () => {
    open();
    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(dialog.querySelector("[data-drawer-head]")).not.toBeNull());
    const head = dialog.querySelector("[data-drawer-head]")!;
    const body = dialog.querySelector("[data-drawer-body]")!;
    expect(head.className).toContain("border-transparent");
    expect(head.className).not.toContain("shadow-sm");
    fireEvent.scroll(body, { target: { scrollTop: 40 } });
    expect(head.className).toContain("shadow-sm");
    fireEvent.scroll(body, { target: { scrollTop: 0 } });
    expect(head.className).not.toContain("shadow-sm");
  });
});
