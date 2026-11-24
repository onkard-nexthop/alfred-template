import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: { kind: string; arg: unknown; opts?: Record<string, unknown> }[] = [];
let n = 0;
vi.mock("sonner", () => ({
  toast: {
    error: (arg: unknown, opts?: Record<string, unknown>) => {
      calls.push({ kind: "error", arg, opts });
      return ++n;
    },
    success: (arg: unknown, opts?: Record<string, unknown>) => {
      calls.push({ kind: "success", arg, opts });
      return ++n;
    },
    dismiss: (id: unknown) => calls.push({ kind: "dismiss", arg: id }),
  },
}));

import { toastDone, toastError } from "./toast";

beforeEach(() => {
  calls.length = 0;
});

describe("toasts", () => {
  it("error toasts close themselves after 8 seconds", () => {
    toastError("Could not save", new Error("x"));
    const e = calls.find((c) => c.kind === "error");
    expect(e?.opts?.duration).toBe(8000);
  });

  it("a new error dismisses the stale one", () => {
    toastError("First", new Error("a"));
    const first = n;
    calls.length = 0;
    toastError("Second", new Error("b"));
    expect(calls[0]).toEqual({ kind: "dismiss", arg: first });
  });

  it("a success dismisses stale errors", () => {
    toastError("Boom", new Error("a"));
    const id = n;
    calls.length = 0;
    toastDone("Saved");
    expect(calls[0]).toEqual({ kind: "dismiss", arg: id });
  });
});
