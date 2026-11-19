import { describe, expect, it } from "vitest";
import { ApiError, retryOnce } from "@/api/api";
import { queryClient } from "./App";

describe("default query retry", () => {
  it("is retryOnce, so a 503 shows its error and Retry at once", () => {
    expect(queryClient.getDefaultOptions().queries?.retry).toBe(retryOnce);
  });

  it("retries a failure once, and never a 503", () => {
    expect(retryOnce(0, new ApiError(500, "boom"))).toBe(true);
    expect(retryOnce(1, new ApiError(500, "boom"))).toBe(false);
    expect(retryOnce(0, new ApiError(503, "refused"))).toBe(false);
  });
});
