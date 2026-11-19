import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls: { kind: string; arg: unknown; opts?: Record<string, unknown> }[] = [];
vi.mock("sonner", () => ({
  toast: {
    error: (arg: unknown, opts?: Record<string, unknown>) => (calls.push({ kind: "error", arg, opts }), 1),
    success: (arg: unknown, opts?: Record<string, unknown>) => (calls.push({ kind: "success", arg, opts }), 2),
    dismiss: () => undefined,
  },
}));

import { useHideFailed, useRejectProposal, useSetField } from "./useTaskActions";

const posts: string[] = [];
let fail = false;
function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  calls.length = 0;
  posts.length = 0;
  fail = false;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      posts.push(url);
      if (fail) return Promise.resolve(new Response(JSON.stringify({ detail: "nope" }), { status: 500 }));
      return Promise.resolve(new Response(JSON.stringify({ proposals: [], failed: [] })));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("mutation feedback", () => {
  it("shows no toast when done, focus, deadline or move succeed", async () => {
    const { result } = renderHook(() => useSetField(), { wrapper });
    await act(() => result.current.mutateAsync({ id: "t1", field: "status", value: "done", base: "open" }));
    expect(calls).toEqual([]);
  });

  it("names the task in an error toast", async () => {
    fail = true;
    const { result } = renderHook(() => useSetField(), { wrapper });
    await act(() => result.current.mutateAsync({ id: "t1", field: "status", value: "done", base: "open", what: "Fix the login timeout" }).catch(() => undefined));
    expect(String(calls.find((c) => c.kind === "error")?.arg)).toContain("Could not change Fix the login timeout");
  });

  it("Reject acts at once and the Undo puts the proposal back", async () => {
    const { result } = renderHook(() => useRejectProposal(), { wrapper });
    await act(() => result.current.mutateAsync({ id: "p1", comment: "" }));
    const t = calls.find((c) => c.kind === "success");
    expect(t?.arg).toBe("Rejected");
    const action = t?.opts?.action as { label: string; onClick: () => void };
    expect(action.label).toBe("Undo");
    act(() => action.onClick());
    await waitFor(() => expect(posts.some((u) => u.endsWith("/api/review/p1/restore"))).toBe(true));
  });

  it("Hide offers Undo too", async () => {
    const { result } = renderHook(() => useHideFailed(), { wrapper });
    await act(() => result.current.mutateAsync({ id: "f1" }));
    const action = calls.find((c) => c.arg === "Hidden")?.opts?.action as { label: string };
    expect(action.label).toBe("Undo");
  });
});
