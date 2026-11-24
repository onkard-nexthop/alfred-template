import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";

afterEach(() => vi.unstubAllGlobals());

const src = readFileSync("src/pages/Task.tsx", "utf8");

describe("Task drawer", () => {
  it("shows the load error inside the drawer", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("boom", { status: 500 }))));
    const router = createMemoryRouter(routes, { initialEntries: ["/tasks/x"] });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );
    const alert = await screen.findByRole("alert");
    expect(alert.closest("[role='dialog']")).not.toBeNull();
    expect(alert.textContent).toContain("Can't load the task.");
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });

  it("scrolls long content in both drawers", () => {
    const contents = src.match(/<SheetContent [^>]*>/g) ?? [];
    expect(contents.length).toBe(2);
    // The loading drawer scrolls as a whole. The loaded drawer keeps its header fixed and scrolls the body.
    expect(contents[0]).toContain("overflow-y-auto");
    expect(contents[1]).toContain("overflow-hidden");
    expect(src).toMatch(/data-drawer-body[^\n]*overflow-y-auto/);
  });

  it("keeps the focus star clear of the Close button", () => {
    expect(src).toContain('<div className="flex items-center gap-2 pr-8">');
  });
});
