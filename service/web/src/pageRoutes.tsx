import type { RouteObject } from "react-router";
import Board from "./pages/Board";
import History from "./pages/History";
import Log from "./pages/Log";
import LogDay from "./pages/LogDay";
import People from "./pages/People";
import Person from "./pages/Person";
import Project from "./pages/Project";
import Projects from "./pages/Projects";
import Review from "./pages/Review";
import Task from "./pages/Task";
import Today from "./pages/Today";
import { RouteErrorBoundary } from "./shell/ErrorBoundary";
import { NotFound } from "./shell/NotFound";

const errorElement = <RouteErrorBoundary />;

/**
 * The pages behind the shell, keyed by path. Shared by routes.tsx (as the shell's children)
 * and AppShell (which renders these again against a background location, underneath the
 * Task drawer, when a route navigates to a task with one in its state).
 */
export const pageRoutes: RouteObject[] = [
  { path: "/", element: <Today />, errorElement, handle: { title: "Today" } },
  { path: "/board", element: <Board />, errorElement, handle: { title: "Board", views: { projects: "Board · Projects", timeline: "Board · Timeline", reading: "Board · Reading", reviews: "Board · Review list" } } },
  { path: "/tasks/:taskId", element: <Task />, errorElement, handle: { title: "Task" } },
  { path: "/projects", element: <Projects />, errorElement, handle: { title: "Projects" } },
  { path: "/projects/:slug", element: <Project />, errorElement, handle: { title: "Project" } },
  { path: "/people", element: <People />, errorElement, handle: { title: "People" } },
  { path: "/people/:slug", element: <Person />, errorElement, handle: { title: "Person" } },
  { path: "/log", element: <Log />, errorElement, handle: { title: "Log" } },
  { path: "/log/:date", element: <LogDay />, errorElement, handle: { title: "Log day" } },
  { path: "/review", element: <Review />, errorElement, handle: { title: "Review" } },
  { path: "/history", element: <History />, errorElement, handle: { title: "Commits" } },
  { path: "*", element: <NotFound />, errorElement, handle: { title: "Not found" } },
];
