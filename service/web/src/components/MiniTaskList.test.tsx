import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MiniTaskList } from "@/components/MiniTaskList";
import { useTaskKeys } from "@/hooks/useTaskKeys";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];
const mk = (id: string, extra: Partial<TaskSummary> = {}): TaskSummary => ({
  id, title: `Task ${id}`, color: "", deadline: null, deprioritized: false, focus: false, kind: "task",
  overdue: false, pending: false, priority: null, project: "", project_name: "", review: false, status: "active", updated: null, created: null, ...extra,
});
const TASKS = [mk("p1", { deadline: "2099-12-01" }), mk("p2")];

function Page({ tasks = TASKS }: { tasks?: TaskSummary[] }) {
  const keys = useTaskKeys(tasks, "2026-11-13");
  return <MiniTaskList tasks={tasks} empty="none" keys={keys} />;
}
function wrap(ui: React.ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("MiniTaskList", () => {
  it("renders TaskRow rows with a due chip instead of the raw date", () => {
    wrap(<Page />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Dec 1")).toBeInTheDocument();
    expect(screen.queryByText("2099-12-01")).toBeNull();
  });

  it("j and k move the cursor", async () => {
    wrap(<Page />);
    const rows = screen.getAllByRole("listitem");
    await userEvent.keyboard("j");
    expect(rows[0]).toHaveAttribute("data-cursor", "true");
    await userEvent.keyboard("j");
    expect(rows[1]).toHaveAttribute("data-cursor", "true");
    await userEvent.keyboard("k");
    expect(rows[0]).toHaveAttribute("data-cursor", "true");
  });

  it("has a row Archive button that queues status=archived", async () => {
    const posts: { url: string; body: unknown }[] = [];
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      posts.push({ url, body: JSON.parse(String(init?.body ?? "null")) });
      return Promise.resolve(new Response(JSON.stringify({ made: [{ id: "p1", intent_id: "i" }], failed: [] })));
    }));
    wrap(<Page />);
    await userEvent.click(screen.getAllByRole("button", { name: "Archive" })[0]);
    await waitFor(() => expect(posts.some((p) => p.url.includes("/api/bulk"))).toBe(true));
    expect(posts.find((p) => p.url.includes("/api/bulk"))?.body).toEqual({ ids: ["p1"], field: "status", value: "archived", bases: {} });
  });

  it("shows the empty line", () => {
    wrap(<Page tasks={[]} />);
    expect(screen.getByText("none")).toBeInTheDocument();
  });
});
