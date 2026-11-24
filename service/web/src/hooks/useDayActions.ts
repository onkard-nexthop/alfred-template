import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/api";
import { toastDone, toastError } from "@/lib/toast";

/** A day is edited like a task: describe replaces the report, note adds a Log line.
 * Both queue an intent. Broad invalidation refetches the day when the applier lands it. */
export function useDescribeDay() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { date: string; body: string }) => api("post", "/api/days/{date}/describe", { params: { date: v.date }, json: { body: v.body } }),
    onSuccess: () => {
      void qc.invalidateQueries();
      toastDone("Report saved");
    },
    onError: (e) => toastError("Could not save the report", e),
  });
}

export function useDayNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { date: string; text: string }) => api("post", "/api/days/{date}/note", { params: { date: v.date }, json: { text: v.text } }),
    onSuccess: () => void qc.invalidateQueries(),
    onError: (e) => toastError("Could not add that note", e),
  });
}
