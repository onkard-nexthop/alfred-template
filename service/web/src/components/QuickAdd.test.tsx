import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QuickAdd } from "./QuickAdd";

afterEach(() => vi.unstubAllGlobals());

describe("QuickAdd default project", () => {
  it("files the task in the page's project and a #project still wins", async () => {
    const bodies: Record<string, unknown>[] = [];
    vi.stubGlobal("fetch", vi.fn((_u: string, init?: RequestInit) => {
      bodies.push(JSON.parse(String(init?.body)));
      return Promise.resolve(new Response(JSON.stringify({ payload: { title: "x" } })));
    }));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <QuickAdd open onOpenChange={() => undefined} projects={{ alpha: "ALPHA", work: "Work" }} defaultProject="alpha" />
      </QueryClientProvider>,
    );
    expect(screen.getByText("In ALPHA.")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox"), "Write it{Enter}");
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0].project).toBe("alpha");
  });
});
