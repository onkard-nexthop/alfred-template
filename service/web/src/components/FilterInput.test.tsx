import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FilterInput } from "@/components/FilterInput";
import { routes } from "@/routes";

afterEach(() => vi.unstubAllGlobals());

function Harness() {
  const [v, setV] = useState("");
  return <FilterInput noun="things" value={v} onChange={setV} />;
}

describe("FilterInput", () => {
  it("has a label, a slash hint, and the first Esc clears the text", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const input = screen.getByLabelText("Filter things") as HTMLInputElement;
    expect(input.hasAttribute("data-filter")).toBe(true);
    expect(screen.getByText("/")).toBeTruthy();
    await user.type(input, "abc");
    expect(input.value).toBe("abc");
    expect(screen.queryByText("/")).toBeNull();
    await user.keyboard("{Escape}");
    expect(input.value).toBe("");
  });
});

describe("People filter", () => {
  it("shows No matches with Clear filters, which restores the list", async () => {
    const people = [{ slug: "ann", name: "Ann Lee", role: "", org: "", slack_id: "", summary: "" }];
    vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(url.includes("/api/people") ? people : {})))));
    const user = userEvent.setup();
    const router = createMemoryRouter(routes, { initialEntries: ["/people"] });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );
    await user.type(await screen.findByLabelText("Filter people"), "zzz");
    expect(await screen.findByText("No matches")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(await screen.findByText("Ann Lee")).toBeTruthy();
    expect((screen.getByLabelText("Filter people") as HTMLInputElement).value).toBe("");
  });
});

describe("toolbar control height", () => {
  it("the filter input and the Board tabs are both 32px (h-8)", async () => {
    const { readFileSync } = await import("node:fs");
    render(<Harness />);
    const cls = screen.getByRole("searchbox").className.split(/\s+/);
    expect(cls).toContain("h-8");
    expect(cls).not.toContain("h-9");
    const board = readFileSync("src/pages/Board.tsx", "utf8");
    expect(board).toContain("group-data-[orientation=horizontal]/tabs:h-8");
    expect(board).toContain('className="h-[30px] flex-none');
  });
});
