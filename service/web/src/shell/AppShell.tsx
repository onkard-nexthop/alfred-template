import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Outlet, useLocation, useMatches, useNavigate, useRoutes, useSearchParams, type Location } from "react-router";
import { Search, X } from "lucide-react";
import { agent } from "@/agent";
import { Button } from "@/components/ui/button";
import { SidebarInset, SidebarProvider, useSidebar } from "@/components/ui/sidebar";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { CommandPalette } from "./CommandPalette";
import { ErrorBoundary } from "./ErrorBoundary";
import { Kbd } from "./Kbd";
import { ShortcutsSheet } from "./ShortcutsSheet";
import { AppSidebar } from "./Sidebar";
import { readCollapsed, writeCollapsed } from "./sidebarState";
import { readHintDismissed, writeHintDismissed } from "./hint";
import { SidebarToggle } from "./SidebarToggle";
import { Tip } from "./Tip";
import { pageRoutes } from "@/pageRoutes";
import { portalUrl } from "./shortcuts";
import { useTrackHistory } from "./useBackTo";
import { useReturnFocus } from "./useReturnFocus";
import { useHotkeys } from "./useHotkeys";

/** Each route names its top bar title in `handle: { title }`. */
/** A route's `title` names the page. Its optional `views` maps a `?view=` value to a title of its own. */
function useRouteTitle(): string {
  const matches = useMatches();
  const [params] = useSearchParams();
  const view = params.get("view");
  for (let i = matches.length - 1; i >= 0; i--) {
    const h = matches[i].handle as { title?: string; views?: Record<string, string> } | undefined;
    if (view && h?.views?.[view]) return h.views[view];
    if (h?.title) return h.title;
  }
  return agent.name;
}

function Frame({ banner }: { banner?: ReactNode }) {
  const [overlay, setOverlayState] = useState<"palette" | "sheet" | null>(null);
  const current = useRef(overlay);
  const focus = useReturnFocus();
  // The opener is whatever had focus when the first overlay opened.
  const setOverlay = (next: "palette" | "sheet" | null) => {
    if (current.current === null && next !== null) focus.remember();
    current.current = next;
    setOverlayState(next);
  };
  const [hintGone, setHintGone] = useState(readHintDismissed);
  const navigate = useNavigate();
  const { toggleSidebar } = useSidebar();
  const location = useLocation();
  const { pathname } = location;
  const title = useRouteTitle();
  // A page that opens over another one navigates with { state: { background: location } } so the
  // page behind stays visible instead of being replaced. Render that background page again at its
  // own location, underneath the Outlet (which then renders the overlay route). A direct load has
  // no background, so the overlay route alone fills the page.
  const background = (location.state as { background?: Location } | null)?.background;
  const backgroundElement = useRoutes(pageRoutes, background ?? location);
  const portal = useMemo(portalUrl, []);
  useTrackHistory();
  useEffect(() => {
    document.title = `${title} · ${agent.name}`;
  }, [title]);

  const goTo = agent.pages.map((p) => ({ keys: p.keys, run: () => void navigate(p.to) }));
  useHotkeys([
    ...goTo,
    ...(portal ? [{ keys: "g u", run: () => void (window.location.href = portal) }] : []),
    { keys: "?", run: () => setOverlay("sheet") },
    { keys: "mod+k", run: () => setOverlay(current.current === "palette" ? null : "palette") },
    { keys: "mod+\\", run: () => toggleSidebar() },
    {
      keys: "/",
      run: () => {
        const filter = document.querySelector<HTMLInputElement>("[data-filter]");
        if (!filter) return setOverlay("palette");
        filter.focus();
        filter.select();
      },
    },
  ]);

  return (
    <>
      <AppSidebar onShowShortcuts={() => setOverlay("sheet")} />
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-20 flex h-12 shrink-0 items-center gap-2 border-b bg-background px-4 md:px-6">
          <SidebarToggle />
          <h1 className="truncate text-sm font-semibold">{title}</h1>
          <span className="flex-1" />
          <Tip label={`${agent.searchLabel} (⌘K)`} side="bottom">
            <Button variant="outline" size="sm" onClick={() => setOverlay("palette")}>
              <Search aria-hidden="true" />
              <span className="sr-only sm:not-sr-only">Search</span>
              <Kbd keys="⌘ K" />
            </Button>
          </Tip>
        </header>
        {banner}
        <div className="min-w-0 flex-1 p-4 md:p-6">
          {!hintGone && agent.hint && pathname === agent.pages[0]?.to && (
            <div role="note" className="mb-4 flex items-center gap-2 rounded-xl border bg-card px-3 py-2 text-sm shadow-xs">
              <span className="min-w-0 flex-1">
                {agent.hint}
                <span className="coarse:hidden"> Press ? for shortcuts.</span>
              </span>
              <Button
                variant="ghost"
                size="icon"
                className="size-7 coarse:size-9"
                aria-label="Dismiss hint"
                onClick={() => {
                  writeHintDismissed();
                  setHintGone(true);
                }}
              >
                <X aria-hidden="true" />
              </Button>
            </div>
          )}
          {background && <ErrorBoundary key={`bg:${background.pathname}`}>{backgroundElement}</ErrorBoundary>}
          <ErrorBoundary key={pathname}>
            <Outlet />
          </ErrorBoundary>
        </div>
      </SidebarInset>
      <CommandPalette open={overlay === "palette"} onOpenChange={(o) => setOverlay(o ? "palette" : null)} openSheet={() => setOverlay("sheet")} onCloseAutoFocus={focus.onCloseAutoFocus} />
      <ShortcutsSheet open={overlay === "sheet"} onOpenChange={(o) => setOverlay(o ? "sheet" : null)} onCloseAutoFocus={focus.onCloseAutoFocus} />
      <Toaster />
    </>
  );
}

/**
 * The frame around every page: sidebar, top bar, content, overlays and the toast host.
 * The first-visit hint shows on the home route only: the first page in `agent.pages`.
 */
export function AppShell({ banner }: { banner?: ReactNode }) {
  const [open, setOpen] = useState(() => !readCollapsed());
  return (
    <TooltipProvider>
      <SidebarProvider
        open={open}
        onOpenChange={(o) => {
          setOpen(o);
          writeCollapsed(!o);
        }}
      >
        <Frame banner={banner} />
      </SidebarProvider>
    </TooltipProvider>
  );
}
