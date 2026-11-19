import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { useStatus } from "@/shell/useShellQueries";

const SECOND = 1000;

/** The lists (Today, Board, Review) refetch every 30 s while the tab is visible and pause while it is hidden. */
export const LIST_REFRESH = { refetchInterval: 30 * SECOND, refetchIntervalInBackground: false } as const;

export const useHome = () => useQuery({ queryKey: ["home"], queryFn: () => api("get", "/api/home"), ...LIST_REFRESH });

export const useBoard = () => useQuery({ queryKey: ["board"], queryFn: () => api("get", "/api/board"), ...LIST_REFRESH });

export const useTask = (taskId: string) =>
  useQuery({ queryKey: ["task", taskId], queryFn: () => api("get", "/api/tasks/{task_id}", { params: { task_id: taskId } }) });

export const useProjects = () => useQuery({ queryKey: ["projects"], queryFn: () => api("get", "/api/projects") });

export const useProject = (slug: string) =>
  useQuery({ queryKey: ["project", slug], queryFn: () => api("get", "/api/projects/{slug}", { params: { slug } }) });

export const usePeople = () => useQuery({ queryKey: ["people"], queryFn: () => api("get", "/api/people") });

export const usePerson = (slug: string) =>
  useQuery({ queryKey: ["person", slug], queryFn: () => api("get", "/api/people/{slug}", { params: { slug } }) });

export const useLog = () => useQuery({ queryKey: ["log"], queryFn: () => api("get", "/api/log") });

export const useLogDay = (date: string) =>
  useQuery({ queryKey: ["log", date], queryFn: () => api("get", "/api/log/{date}", { params: { date } }) });

export const useReview = () => useQuery({ queryKey: ["review"], queryFn: () => api("get", "/api/review"), ...LIST_REFRESH });

export const useHistory = () => useQuery({ queryKey: ["history"], queryFn: () => api("get", "/api/history") });

/** True while the applier is not running, or the service cannot be reached. Buttons that write stay off. */
export function useOffline(): boolean {
  const { data, isError } = useStatus();
  return isError || !data || !data.online || data.applier !== "running";
}
