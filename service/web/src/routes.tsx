import type { RouteObject } from "react-router";
import { Banners } from "./components/Banners";
import { pageRoutes } from "./pageRoutes";
import { AppShell } from "./shell/AppShell";
import { RouteErrorBoundary } from "./shell/ErrorBoundary";

/** Every route sits inside the shell. `handle.title` names the top bar. */
export const routes: RouteObject[] = [
  {
    element: <AppShell banner={<Banners />} />,
    errorElement: <RouteErrorBoundary />,
    children: pageRoutes,
  },
];
