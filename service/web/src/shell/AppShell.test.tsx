import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agent } from "@/agent";
import { AppShell } from "./AppShell";
import { storageKey } from "./storageKey";

// The shell renders these again, under an overlay route, when a page navigates with a background.
vi.mock("@/pageRoutes", async () => {
  const { createElement } = await import("react");
  const Boom = () => {
    throw new Error("background page crashed");
  };
  return {
    pageRoutes: [
      { path: "/", element: createElement("p", null, "background list") },
      { path: "/crash", element: createElement(Boom) },
      { path: "*", element: createElement("p", null, "background fallback") },
    ],
  };
});

let status: Record<string, unknown> = { agent: agent.id, version: "1.2.3", online: true, applier: "running", asks: 2, lines: ["Waiter alive", "Queued jobs 3"] };

beforeEach(() => {
  localStorage.clear();
  status = { agent: agent.id, version: "1.2.3", online: true, applier: "running", asks: 2, lines: ["Waiter alive", "Queued jobs 3"] };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(url.includes("/api/status") ? status : { items: [] })))),
  );
});
afterEach(() => vi.unstubAllGlobals());

function mount(path = "/", state?: unknown) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter([
    { element: <AppShell />, children: [{ path: "/", element: <p>page body</p>, handle: { title: "Inbox" } }, { path: "/other", element: <p>other body</p>, handle: { title: "Other", views: { sub: "Other sub" } } }] },
  ], { initialEntries: [{ pathname: path.split("?")[0], search: path.includes("?") ? `?${path.split("?")[1]}` : "", state }] });
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const sidebar = () => document.querySelector('[data-slot="sidebar"]');

describe("document title", () => {
  it("uses the route title, and a view's own title when ?view= names one", async () => {
    mount("/other");
    await waitFor(() => expect(document.title).toBe(`Other · ${agent.name}`));
    cleanup();
    mount("/other?view=sub");
    await waitFor(() => expect(document.title).toBe(`Other sub · ${agent.name}`));
    cleanup();
    mount("/other?view=unknown");
    await waitFor(() => expect(document.title).toBe(`Other · ${agent.name}`));
  });
});

describe("status line", () => {
  it("is one line: dot, Online and the to-review count", async () => {
    mount();
    const line = await screen.findByRole("button", { name: /Online/ });
    expect(line).toHaveTextContent("Online");
    expect(line).toHaveTextContent(`2 ${agent.asksLabel}`);
    expect(screen.queryByText("Waiter alive")).toBeNull();
  });

  it("opens a popover with the shell rows and the agent's own lines", async () => {
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Online/ }));
    const pop = await screen.findByText("Waiter alive");
    const box = pop.closest('[data-slot="popover-content"]') as HTMLElement;
    expect(within(box).getByText("Queued jobs 3")).toBeInTheDocument();
    expect(within(box).getByText("applier running")).toBeInTheDocument();
    expect(within(box).getByText("v1.2.3")).toBeInTheDocument();
  });

  it("explains the count in a tooltip", async () => {
    mount();
    await screen.findByRole("button", { name: /Online/ });
    await userEvent.hover(screen.getByText(`2 ${agent.asksLabel}`));
    expect(await screen.findByRole("tooltip")).toHaveTextContent(agent.asksTooltip);
  });

  it("renders a status without lines", async () => {
    delete status.lines;
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Online/ }));
    expect(await screen.findByText("applier running")).toBeInTheDocument();
  });

  it("shows the offline state", async () => {
    status = { ...status, online: false, applier: "offline", asks: 0 };
    mount();
    const line = await screen.findByRole("button", { name: /Offline/ });
    expect(line).toHaveTextContent(`0 ${agent.asksLabel}`);
    await userEvent.click(line);
    expect(await screen.findByText("applier offline")).toHaveClass("text-destructive");
  });
});

describe("sidebar collapse", () => {
  it("the Collapse row collapses to the rail, and the rail shows an expand button", async () => {
    mount();
    await screen.findByRole("button", { name: /Online/ });
    await userEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    expect(localStorage.getItem(storageKey("sidebar"))).toBe("collapsed");
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
  });

  it("starts collapsed when the choice was stored, and expands again", async () => {
    localStorage.setItem(storageKey("sidebar"), "collapsed");
    mount();
    expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    await userEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(sidebar()).toHaveAttribute("data-state", "expanded");
    expect(localStorage.getItem(storageKey("sidebar"))).toBeNull();
  });

  it("Cmd+backslash toggles", async () => {
    mount();
    await screen.findByRole("button", { name: /Online/ });
    fireEvent.keyDown(document.body, { key: "\\", metaKey: true });
    await waitFor(() => expect(sidebar()).toHaveAttribute("data-state", "collapsed"));
  });

  it("works when storage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    mount();
    expect(sidebar()).toHaveAttribute("data-state", "expanded");
    await userEvent.click(screen.getByRole("button", { name: "Toggle sidebar" }));
    expect(sidebar()).toHaveAttribute("data-state", "collapsed");
    vi.restoreAllMocks();
  });

  it("has one Collapse control and a Toggle sidebar button with a tooltip", async () => {
    mount();
    await screen.findByRole("button", { name: /Online/ });
    expect(screen.getAllByRole("button", { name: "Collapse sidebar" })).toHaveLength(1);
    await userEvent.hover(screen.getByRole("button", { name: "Toggle sidebar" }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Toggle sidebar (⌘\\)");
  });

  it("the rail's expand button has the Expand tooltip", async () => {
    localStorage.setItem(storageKey("sidebar"), "collapsed");
    mount();
    await userEvent.hover(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Expand (⌘\\)");
  });
});

describe("focus return", () => {
  it("the palette hands focus back to the Search button", async () => {
    mount();
    const search = await screen.findByRole("button", { name: /Search/ });
    await userEvent.click(search);
    await screen.findByRole("dialog");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(search).toHaveFocus();
  });

  it("the shortcuts sheet hands focus back to what had it", async () => {
    mount();
    const search = await screen.findByRole("button", { name: /Search/ });
    search.focus();
    await userEvent.keyboard("?");
    await screen.findByRole("dialog");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(search).toHaveFocus();
  });
});

describe("shortcuts row and first-visit hint", () => {
  it("the Shortcuts row opens the sheet", async () => {
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Shortcuts/ }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Keyboard shortcuts");
  });

  it("shows the hint on the home route only", async () => {
    mount("/other");
    await screen.findByText("other body");
    expect(screen.queryByRole("note")).toBeNull();
    expect(localStorage.getItem(storageKey("hint"))).toBeNull();
  });

  it("shows the hint once and remembers the dismissal", async () => {
    const view = mount();
    expect(await screen.findByRole("note")).toHaveTextContent(`${agent.hint} Press ? for shortcuts.`);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss hint" }));
    expect(screen.queryByRole("note")).toBeNull();
    expect(localStorage.getItem(storageKey("hint"))).toBe("1");
    view.unmount();
    mount();
    await screen.findByRole("button", { name: /Online/ });
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("works when storage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss hint" }));
    expect(screen.queryByRole("note")).toBeNull();
    vi.restoreAllMocks();
  });
});

describe("portal row", () => {
  const viaPortal = () =>
    vi.stubGlobal("location", {
      hostname: `${agent.id}.localhost`,
      protocol: "http:",
      port: "8080",
      pathname: "/",
      search: "",
      hash: "",
      href: `http://${agent.id}.localhost:8080/`,
    });

  it("is one link in the sidebar header that the collapsed rail keeps, as an icon", async () => {
    viaPortal();
    mount();
    const link = await screen.findByRole("link", { name: "Retinue portal" });
    expect(link).toHaveAttribute("href", "http://localhost:8080/");
    const header = document.querySelector('[data-slot="sidebar-header"]') as HTMLElement;
    expect(link.parentElement).toBe(header);
    // No box around the row may hide in the rail: that moved every icon below it.
    for (let el: HTMLElement | null = link; el && el !== header; el = el.parentElement) {
      expect(el.className).not.toContain("group-data-[collapsible=icon]:hidden");
    }
    expect(link).toHaveClass("h-6", "group-data-[collapsible=icon]:justify-center");
    expect(link.querySelector("span")).toHaveClass("group-data-[collapsible=icon]:hidden");
    expect(link.querySelector("span")).toHaveTextContent("← Retinue");
    expect(link.querySelector("svg")).toHaveClass("hidden", "group-data-[collapsible=icon]:block");
  });

  it("has a tooltip with the key, in both states", async () => {
    viaPortal();
    mount();
    const link = await screen.findByRole("link", { name: "Retinue portal" });
    await userEvent.hover(link);
    expect((await screen.findAllByText("Retinue portal (g u)")).length).toBeGreaterThan(0);
  });

  it("is absent without the portal: no row and no empty box that would shift the nav", async () => {
    mount();
    await screen.findByRole("button", { name: /Online/ });
    expect(screen.queryByRole("link", { name: "Retinue portal" })).toBeNull();
    const header = document.querySelector('[data-slot="sidebar-header"]') as HTMLElement;
    expect(header.children).toHaveLength(1);
  });
});

describe("background overlay", () => {
  const background = { pathname: "/", search: "", hash: "", state: null, key: "bg" };

  it("renders the background page under the overlay route", async () => {
    mount("/other", { background });
    const overlay = await screen.findByText("other body");
    const behind = screen.getByText("background list");
    expect(behind.compareDocumentPosition(overlay) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("renders only the page itself when there is no background", async () => {
    mount("/other");
    await screen.findByText("other body");
    expect(screen.queryByText("background list")).toBeNull();
    expect(screen.queryByText("background fallback")).toBeNull();
  });

  it("leaves the overlay standing when the background page crashes", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    mount("/other", { background: { ...background, pathname: "/crash" } });
    expect(await screen.findByText("other body")).toBeInTheDocument();
    expect(screen.queryByText("background list")).toBeNull();
  });
});

describe("g u", () => {
  it("goes to the portal through window.location, which the router's location does not shadow", async () => {
    const loc = {
      hostname: `${agent.id}.localhost`,
      protocol: "http:",
      port: "8080",
      pathname: "/",
      search: "",
      hash: "",
      href: `http://${agent.id}.localhost:8080/`,
    };
    vi.stubGlobal("location", loc);
    mount();
    await screen.findByRole("button", { name: /Online/ });
    await userEvent.keyboard("gu");
    expect(loc.href).toBe("http://localhost:8080/");
  });
});
