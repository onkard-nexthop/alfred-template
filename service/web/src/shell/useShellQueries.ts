import { useQuery } from "@tanstack/react-query";
import { api, pollEvery } from "@/api/api";
import type { components } from "@/api/schema";

export type ShellStatus = components["schemas"]["Status"];
export type SearchItem = components["schemas"]["SearchItem"];

/** The shell reads only /api/status. */
export const fetchStatus = () => api("get", "/api/status");

export function useStatus() {
  return useQuery({ queryKey: ["status"], queryFn: fetchStatus, refetchInterval: pollEvery(5000) });
}

export function useSearchIndex(enabled: boolean) {
  return useQuery({
    queryKey: ["search-index"],
    queryFn: () => api("get", "/api/search-index"),
    enabled,
    staleTime: 10_000,
  });
}
