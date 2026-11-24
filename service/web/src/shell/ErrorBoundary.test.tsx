import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agent } from "@/agent";
import { ErrorBoundary, RouteErrorBoundary } from "./ErrorBoundary";

function Boom(): never {
  throw new Error("kaboom");
}

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  fetchMock = vi.fn(() => Promise.resolve(new Response("{}")));
  vi.stubGlobal("fetch", fetchMock);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});
afterEach(() => vi.restoreAllMocks());

const body = (): { message: string; stack: string; url: string } =>
  JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string);

describe("RouteErrorBoundary", () => {
  it("replaces the router's default screen and reports the error", () => {
    const router = createMemoryRouter([{ path: "/", element: <Boom />, errorElement: <RouteErrorBoundary /> }]);
    render(<RouterProvider router={router} />);
    expect(screen.queryByText(/Unexpected Application Error/)).toBeNull();
    expect(screen.getByRole("alert")).toHaveTextContent("kaboom");
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: `Back to ${agent.pages[0].label}` })).toBeInTheDocument();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/client-error");
    expect(body().message).toBe("kaboom");
    expect(body().stack).toContain("kaboom");
  });

  it("shows the panel for a route that has no match", () => {
    const router = createMemoryRouter([{ path: "/", element: <div />, errorElement: <RouteErrorBoundary /> }], {
      initialEntries: ["/nope"],
    });
    render(<RouterProvider router={router} />);
    expect(screen.getByRole("alert")).toHaveTextContent("404");
  });

  it("Back to the home page goes to /", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...location, assign, reload: vi.fn() });
    const router = createMemoryRouter([{ path: "/", element: <Boom />, errorElement: <RouteErrorBoundary /> }]);
    render(<RouterProvider router={router} />);
    await userEvent.click(screen.getByRole("button", { name: `Back to ${agent.pages[0].label}` }));
    expect(assign).toHaveBeenCalledWith("/");
  });
});

describe("ErrorBoundary", () => {
  it("appends the component stack after the error stack", () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );
    expect(body().stack).toMatch(/kaboom[\s\S]*Component stack:[\s\S]*Boom/);
  });
});
