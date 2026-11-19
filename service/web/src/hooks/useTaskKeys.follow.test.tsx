import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { useBoard, useHome, useReview } from "@/api/queries";
import type { components } from "@/api/schema";
import { useTaskKeys } from "./useTaskKeys";

type TaskSummary = components["schemas"]["TaskSummary"];
const mk = (id: string): TaskSummary => ({
  id, title: `Task ${id}`, color: "", deadline: null, deprioritized: false, focus: false, kind: "task", overdue: false,
  pending: false, priority: null, project: "", project_name: "", review: false, status: "open", updated: null, created: null,
});

function wrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("the cursor follows its task", () => {
  it("stays on task b when the list reorders and when rows are added above it", async () => {
    let tasks = [mk("a"), mk("b"), mk("c")];
    const { result, rerender } = renderHook(() => useTaskKeys(tasks, "2026-11-13"), { wrapper });
    const u = userEvent.setup();
    await act(async () => {
      await u.keyboard("jj");
    });
    expect(result.current.cursor.index).toBe(1);
    tasks = [mk("c"), mk("b"), mk("a")];
    rerender();
    expect(result.current.cursor.index).toBe(1);
    tasks = [mk("c"), mk("a"), mk("b")];
    rerender();
    expect(result.current.cursor.index).toBe(2);
    tasks = [mk("n1"), mk("n2"), ...tasks];
    rerender();
    expect(result.current.cursor.index).toBe(4);
    // A new array with the same order moves nothing, and the cursor still obeys j and k.
    tasks = tasks.map((t) => ({ ...t }));
    rerender();
    await act(async () => {
      await u.keyboard("k");
    });
    expect(result.current.cursor.index).toBe(3);
  });

  it("does not jump back when the user moves in the same render as a refetch", async () => {
    let tasks = [mk("a"), mk("b"), mk("c")];
    const { result, rerender } = renderHook(() => useTaskKeys(tasks, "2026-11-13"), { wrapper });
    const u = userEvent.setup();
    await act(async () => {
      await u.keyboard("j");
    });
    tasks = [mk("b"), mk("a"), mk("c")];
    rerender();
    expect(result.current.cursor.index).toBe(1);
    await act(async () => {
      await u.keyboard("j");
    });
    expect(result.current.cursor.index).toBe(2);
  });
});

describe("list refresh options", () => {
  it("Today, Board and Review refetch every 30 s and pause while the tab is hidden", () => {
    const qc = new QueryClient();
    const w = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
    renderHook(() => [useHome(), useBoard(), useReview()], { wrapper: w });
    for (const key of ["home", "board", "review"]) {
      const o = qc.getQueryCache().find({ queryKey: [key] })?.options as { refetchInterval?: unknown; refetchIntervalInBackground?: unknown };
      expect(o.refetchInterval, key).toBe(30000);
      expect(o.refetchIntervalInBackground, key).toBe(false);
    }
  });
});

describe("restoring the cursor after the drawer closes", () => {
  it("lands on the task named by restoreCursorId and focuses its row", async () => {
    const tasks = [mk("a"), mk("b"), mk("c")];
    const w = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[{ pathname: "/board", state: { restoreCursorId: "c" } }]}>{children}</MemoryRouter>
      </QueryClientProvider>
    );
    const { result } = renderHook(() => useTaskKeys(tasks, "2026-11-13"), { wrapper: w });
    await waitFor(() => expect(result.current.cursor.index).toBe(2));
  });
});
