import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "@/routes";

afterEach(() => vi.unstubAllGlobals());

function show(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const CASES: [string, string, string][] = [
  ["Today", "/", "What's on for you today."],
  ["Project", "/projects/p", "This project's open tasks and notes."],
  ["Day", "/log/2026-11-01", "The journal entry, activity report and every recorded change for this day."],
  ["Review", "/review", "When Alfred is unsure of an edit, or an edit cannot apply, it waits here."],
];

describe("page header stays visible", () => {
  it.each(CASES)("%s on error", async (_n, path, intro) => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("boom", { status: 500 }))));
    show(path);
    expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
    expect(screen.getByText(intro)).toBeTruthy();
  });

  it.each(CASES)("%s while loading", async (_n, path, intro) => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
    show(path);
    expect(await screen.findByText(intro)).toBeTruthy();
    expect(screen.getByLabelText("Loading")).toBeTruthy();
  });

  it.each(CASES)("%s skeleton is three rows with an 8px gap", async (_n, path) => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
    show(path);
    const busy = await screen.findByLabelText("Loading");
    expect(busy.children.length).toBe(3);
    expect(busy.className).toContain("gap-2");
    expect(busy.innerHTML).not.toContain("w-1/3");
  });
});

describe("404 pages", () => {
  it.each([
    ["Project", "/projects/nope", "Project not found", "Back to Projects"],
    ["Person", "/people/nope", "Person not found", "Back to People"],
    ["Day", "/log/2020-01-01", "Day not found", "Back to Log"],
    ["Task", "/tasks/nope", "Task not found", "Back to Board"],
  ])("%s shows not found with no Retry", async (_n, path, title, back) => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: "not found" }), { status: 404 }))));
    show(path);
    expect(await screen.findByText(title)).toBeTruthy();
    expect(screen.getAllByText(back).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
});

describe("header actions", () => {
  const src = (n: string) => readFileSync(`src/pages/${n}.tsx`, "utf8");
  it.each(["Today", "Board", "LogDay"])("%s keeps the header's own 8px gap", (n) => {
    expect(src(n)).not.toContain('<div className="flex gap-2">\n            <CheckNow');
    expect(src(n)).not.toMatch(/actions=\{\s*(data && \()?\s*<div className="flex gap-2">/);
  });
  it("Log links to Commits with a Button", () => {
    expect(src("Log")).toContain('<Button asChild variant="outline" size="sm">\n          <Link to="/history">Commits</Link>');
  });
  it.each([["Projects", "New project"], ["People", "New person"]])("%s has a primary New button with a plus icon", (n, label) => {
    expect(src(n)).toMatch(new RegExp(`<Button size="sm" onClick=\\{\\(\\) => setOpen\\(true\\)\\}>\\n\\s*<Plus aria-hidden="true" />\\n\\s*${label}`));
  });
});
