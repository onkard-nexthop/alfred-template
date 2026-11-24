import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agent } from "@/agent";
import { CheckNow } from "./CheckNow";
import { jobStarted } from "./checkNow";

describe("jobStarted", () => {
  it("is false while the count stays at the baseline", () => {
    expect(jobStarted(0, 1, 1)).toBe(false);
    expect(jobStarted(2, 3, 4)).toBe(false);
  });
  it("is true when the count falls below the baseline", () => {
    expect(jobStarted(0, 1, 0)).toBe(true);
    expect(jobStarted(null, 3, 2)).toBe(true);
  });
  it("is true when the file was claimed before the baseline read", () => {
    expect(jobStarted(2, 2, 2)).toBe(true);
  });
});

let queued: number;
let posts: number;
let postStatus: number;
let online: boolean;

beforeEach(() => {
  queued = 0;
  posts = 0;
  postStatus = 202;
  online = true;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        posts += 1;
        queued += 1; // the request file waits in the queue
        expect(url).toBe(agent.checkNowEndpoint);
        expect(init.body).toBe("{}");
        return Promise.resolve(new Response("{}", { status: postStatus }));
      }
      return Promise.resolve(new Response(JSON.stringify({ online, queued })));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

function mount(props: { pollMs?: number; timeoutMs?: number } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <CheckNow {...props} />
    </QueryClientProvider>,
  );
}

describe("CheckNow", () => {
  it("posts once, reads Requested with the tooltip, and returns when the job starts", async () => {
    mount({ pollMs: 300 });
    await userEvent.click(await screen.findByRole("button", { name: "Check now" }));
    const done = await screen.findByRole("button", { name: "Requested" });
    expect(done).toBeDisabled();
    expect(posts).toBe(1);
    act(() => (done.parentElement as HTMLElement).focus());
    expect(await screen.findByRole("tooltip")).toHaveTextContent(`Asked ${agent.name} to look now. It starts when ${agent.name} is free.`);
    queued = 0; // the applier claims the file
    await waitFor(() => expect(screen.getByRole("button", { name: "Check now" })).toBeEnabled());
    expect(posts).toBe(1);
  });

  it("stops waiting after the timeout", async () => {
    mount({ pollMs: 10_000, timeoutMs: 80 });
    await userEvent.click(await screen.findByRole("button", { name: "Check now" }));
    await screen.findByRole("button", { name: "Requested" });
    await waitFor(() => expect(screen.getByRole("button", { name: "Check now" })).toBeEnabled());
  });

  it("shows one error wording when the post fails, and retries", async () => {
    postStatus = 500;
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Check now" }));
    const retry = await screen.findByRole("button", { name: `Can't reach ${agent.name}. Retry.` });
    postStatus = 202;
    await userEvent.click(retry);
    await screen.findByRole("button", { name: "Requested" });
    expect(posts).toBe(2);
  });

  it("is off with a reason when the agent is offline", async () => {
    online = false;
    mount();
    await waitFor(() => expect(screen.getByRole("button", { name: "Check now" })).toBeDisabled());
    expect(posts).toBe(0);
  });
});
