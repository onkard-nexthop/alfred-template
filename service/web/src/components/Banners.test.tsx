import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Banners } from "./Banners";

afterEach(() => vi.unstubAllGlobals());

function mount(path: string, review: { proposals: unknown[]; failed: unknown[] }) {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(review)))));
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Banners />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Banners", () => {
  it("shows the Review notice on any page", async () => {
    mount("/projects", { proposals: [{}, {}], failed: [{}] });
    expect(await screen.findByText(/3 items need a decision/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", "/review");
  });
  it("says item for one", async () => {
    mount("/", { proposals: [{}], failed: [] });
    expect(await screen.findByText(/1 item needs a decision/)).toBeInTheDocument();
  });
  it("stays out of the way on the Review page and when nothing waits", async () => {
    const { container } = mount("/review", { proposals: [{}], failed: [] });
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
    const empty = mount("/", { proposals: [], failed: [] });
    await new Promise((r) => setTimeout(r, 20));
    expect(empty.container.querySelector("[role=alert]")).toBeNull();
  });
});
