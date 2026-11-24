import { NavLink, useLocation } from "react-router";
import { ChevronsLeft, ChevronsRight, Keyboard } from "lucide-react";
import { agent, type AgentPage } from "@/agent";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar";
import { cn } from "@/lib/utils";
import { Kbd } from "./Kbd";
import { PortalLink } from "./PortalLink";
import { Tip } from "./Tip";
import { useStatus } from "./useShellQueries";

/** One line: a dot, Online or Offline, and how many items wait on the owner. Click for the details. */
function StatusLine() {
  const { data, isError } = useStatus();
  const { isMobile } = useSidebar();
  const online = !!data?.online && !isError;
  const label = !data && !isError ? "Connecting" : online ? "Online" : "Offline";
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="flex min-h-8 w-full items-center gap-2 rounded-md px-2 text-left text-xs text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:px-0"
        >
          <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-full", online ? "bg-success" : "bg-destructive")} />
          <span className={cn("font-medium", !online && data && "text-destructive", "group-data-[collapsible=icon]:sr-only")}>{label}</span>
          {data && (
            <Tip label={agent.asksTooltip} side="top">
              <span className="ml-auto tabular-nums group-data-[collapsible=icon]:sr-only">
                {data.asks} {agent.asksLabel}
              </span>
            </Tip>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent side={isMobile ? "top" : "right"} align="end" className="w-72 p-3 text-xs">
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <span aria-hidden="true" className={cn("size-2 rounded-full", online ? "bg-success" : "bg-destructive")} />
            <strong className={online ? "text-sm" : "text-sm text-destructive"}>{isError ? "Cannot reach the service" : label}</strong>
            {data && <span className="ml-auto text-muted-foreground tabular-nums">v{data.version}</span>}
          </div>
          {data && <div className={cn("tabular-nums", data.applier !== "running" && "text-destructive")}>applier {data.applier}</div>}
          {data?.lines && data.lines.length > 0 && (
            <ul className="flex flex-col gap-0.5 tabular-nums">
              {data.lines.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

/** A visible Shortcuts row. Click opens the sheet. */
function ShortcutsRow({ onShow }: { onShow: () => void }) {
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <SidebarMenuButton onClick={onShow} tooltip="Shortcuts (?)">
          <Keyboard aria-hidden="true" />
          <span>Shortcuts</span>
          <Kbd keys="?" className="ml-auto group-data-[collapsible=icon]:hidden" />
        </SidebarMenuButton>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

/** A visible Collapse row. In the icon rail it is the expand chevron. Hidden in the phone drawer. */
function CollapseRow() {
  const { state, toggleSidebar, isMobile } = useSidebar();
  if (isMobile) return null;
  const collapsed = state === "collapsed";
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <SidebarMenuButton
          onClick={toggleSidebar}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          tooltip={{ children: collapsed ? "Expand (⌘\\)" : "Collapse (⌘\\)" }}
        >
          {collapsed ? <ChevronsRight aria-hidden="true" /> : <ChevronsLeft aria-hidden="true" />}
          <span className="group-data-[collapsible=icon]:hidden">Collapse</span>
          <Kbd keys={"⌘ \\"} className="ml-auto group-data-[collapsible=icon]:hidden" />
        </SidebarMenuButton>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

/** Logo and name, the portal link, nav items with their g keys, a status line, the Shortcuts row and the Collapse row. */
export function AppSidebar({ onShowShortcuts }: { onShowShortcuts: () => void }) {
  const { pathname, state } = useLocation();
  // A PR opened from History keeps History lit.
  const from = (state as { from?: unknown } | null)?.from;
  const fromHistory = pathname.startsWith("/pr/") && typeof from === "string" && from.startsWith("/history");
  const active = (page: AgentPage) =>
    fromHistory ? page.to === "/history" : page.to === "/" ? pathname === "/" || (page.alsoActive ?? []).some((p) => pathname.startsWith(p)) : pathname.startsWith(page.to);
  return (
    <Sidebar collapsible="icon" role="navigation" aria-label="Sidebar">
      <SidebarHeader>
        <div className="flex items-center gap-2 px-1">
          <img src={agent.logo} alt="" width="24" height="24" className="size-6 shrink-0 rounded-md" />
          <span className="text-base font-semibold tracking-tight group-data-[collapsible=icon]:hidden">{agent.name}</span>
        </div>
        <PortalLink />
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              {agent.pages.map((p) => (
                <SidebarMenuItem key={p.to}>
                  <SidebarMenuButton
                    asChild
                    isActive={active(p)}
                    tooltip={p.label}
                    className="data-[active=true]:text-brand"
                  >
                    <NavLink to={p.to} end>
                      <p.icon aria-hidden="true" />
                      <span>{p.label}</span>
                      <Kbd keys={p.keys} className="ml-auto group-data-[collapsible=icon]:hidden" />
                    </NavLink>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <StatusLine />
        <ShortcutsRow onShow={onShowShortcuts} />
        <CollapseRow />
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
