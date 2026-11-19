import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { useTaskKeys } from "./useTaskKeys";
import type { components } from "@/api/schema";

type TaskSummary = components["schemas"]["TaskSummary"];
const mk = (id: string): TaskSummary => ({
  id, title: `Task ${id}`, color: "", deadline: null, deprioritized: false, focus: false, kind: "task", overdue: false,
  pending: false, priority: null, project: "", project_name: "", review: false, status: "open", updated: null, created: null,
});
const TASKS = [mk("a"), mk("b"), mk("c")];

function wrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("useTaskKeys Esc", () => {
  it("first Esc clears the selection and keeps the cursor, the next clears the cursor", async () => {
    const { result } = renderHook(() => useTaskKeys(TASKS, "2026-11-13"), { wrapper });
    const u = userEvent.setup();
    await act(async () => {
      await u.keyboard("jxjx");
    });
    expect(result.current.selected.size).toBe(2);
    await act(async () => {
      await u.keyboard("{Escape}");
    });
    expect(result.current.selected.size).toBe(0);
    expect(result.current.cursor.index).toBe(1);
    await act(async () => {
      await u.keyboard("{Escape}");
    });
    expect(result.current.cursor.index).toBe(-1);
  });
});
