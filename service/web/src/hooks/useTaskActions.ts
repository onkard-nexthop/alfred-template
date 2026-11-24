import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/api";
import { toastDone, toastError, toastUndo } from "@/lib/toast";

/** The thing an error toast names: one task's title, or a count. */
export function taskWhat(tasks: { title: string }[]): string {
  return tasks.length === 1 ? tasks[0].title : `${tasks.length} tasks`;
}

/** Every write queues an intent and is picked up by the apply-loop within a few seconds.
 * Broad invalidation (rather than per-row cache patching) is simplest and correct here:
 * every read endpoint is cheap (backed by local Markdown), so a short-lived "pending"
 * flag on the row plus a refetch reads as fast as true optimistic patching would. */
function useInvalidateAll() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries();
}

export type TaskField = "status" | "focus_today" | "deadline" | "priority" | "project" | "deprioritized" | "review" | "jira" | "pr";

export function useSetField() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { id: string; field: TaskField; value: string; base: string; what?: string }) =>
      api("post", "/api/tasks/{task_id}/field", { params: { task_id: v.id }, json: { field: v.field, value: v.value, base: v.base } }),
    onSuccess: invalidate,
    onError: (e, v) => toastError(v.what ? `Could not change ${v.what}` : "Could not change the task", e),
  });
}

export function useBulkField() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { ids: string[]; field: TaskField; value: string; bases: Record<string, string>; what?: string }) =>
      api("post", "/api/bulk", { json: { ids: v.ids, field: v.field, value: v.value, bases: v.bases } }),
    onSuccess: invalidate,
    onError: (e, v) => toastError(v.what ? `Could not change ${v.what}` : "Could not change those tasks", e),
  });
}

/**
 * Archive tasks from the website. The click is the owner's word for `archived`. The write goes
 * through the bulk endpoint with no base, so the service reads each file's current status.
 * The toast's Undo queues `active` with base `archived`; the applier moves the file back.
 */
export function useArchive() {
  const invalidate = useInvalidateAll();
  const bulk = useMutation({
    mutationFn: (v: { ids: string[]; value: "archived" | "active"; what?: string }) =>
      api("post", "/api/bulk", {
        json: {
          ids: v.ids,
          field: "status",
          value: v.value,
          bases: v.value === "active" ? Object.fromEntries(v.ids.map((id) => [id, "archived"])) : {},
        },
      }),
    onError: (e, v) => toastError(`Could not ${v.value === "active" ? "restore" : "archive"} ${v.what ?? "that"}`, e),
  });
  const restore = (ids: string[], what?: string) =>
    bulk.mutate(
      { ids, value: "active", what },
      {
        onSuccess: () => {
          invalidate();
          toastDone("Restored");
        },
      },
    );
  return {
    isPending: bulk.isPending,
    /** `what` names the task in an error toast. */
    archive: (ids: string[], what?: string) => {
      if (ids.length === 0) return;
      bulk.mutate(
        { ids, value: "archived", what },
        {
          onSuccess: () => {
            invalidate();
            toastUndo(ids.length === 1 ? "Archived" : `Archived ${ids.length} tasks`, () => restore(ids, what));
          },
        },
      );
    },
  };
}

export function useNewTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (json: { title: string; project: string; deadline: string; priority: string; focus_today: string; kind: string; body: string }) =>
      api("post", "/api/tasks/new", { json }),
    onSuccess: (res) => {
      invalidate();
      toastDone(`Created "${res.payload.title as string}"`);
    },
    onError: (e) => toastError("Could not create the task", e),
  });
}

export function useRankTasks() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { order: string[]; scope: string }) => api("post", "/api/tasks/rank", { json: v }),
    onSuccess: invalidate,
    onError: (e) => toastError("Could not save the order", e),
  });
}

export function useDescribeTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { id: string; body: string }) => api("post", "/api/tasks/{task_id}/describe", { params: { task_id: v.id }, json: { body: v.body } }),
    onSuccess: () => {
      invalidate();
      toastDone("Description saved");
    },
    onError: (e) => toastError("Could not save the description", e),
  });
}

export function useTaskNote() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { id: string; text: string }) => api("post", "/api/tasks/{task_id}/note", { params: { task_id: v.id }, json: { text: v.text } }),
    onSuccess: invalidate,
    onError: (e) => toastError("Could not add that note", e),
  });
}

export function useCancelIntent() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (intentId: string) => api("delete", "/api/pending/{intent_id}", { params: { intent_id: intentId } }),
    onSuccess: () => {
      invalidate();
      toastDone("Undone");
    },
    onError: (e) => toastError("That edit is already being written", e),
  });
}

export function useNewProject() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (json: { name: string; objectives: string; description: string }) => api("post", "/api/projects/new", { json }),
    onSuccess: () => {
      invalidate();
      toastDone("Project created");
    },
    onError: (e) => toastError("Could not create the project", e),
  });
}

export function useRankProjects() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (order: string[]) => api("post", "/api/projects/rank", { json: { order } }),
    onSuccess: () => {
      invalidate();
      toastDone("Project order saved");
    },
    onError: (e) => toastError("Could not reorder projects", e),
  });
}

export function useProjectNote() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { slug: string; text: string }) => api("post", "/api/projects/{slug}/note", { params: { slug: v.slug }, json: { text: v.text } }),
    onSuccess: invalidate,
    onError: (e) => toastError("Could not add that note", e),
  });
}

export function useNewPerson() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (json: { name: string; role: string; org: string; slack_id: string; text: string }) => api("post", "/api/people/new", { json }),
    onSuccess: () => {
      invalidate();
      toastDone("Person added");
    },
    onError: (e) => toastError("Could not add that person", e),
  });
}

export function usePersonNote() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { slug: string; text: string }) => api("post", "/api/people/{slug}/note", { params: { slug: v.slug }, json: { text: v.text } }),
    onSuccess: invalidate,
    onError: (e) => toastError("Could not add that note", e),
  });
}

export function useAsk() {
  return useMutation({
    mutationFn: (text: string) => api("post", "/api/ask", { json: { text } }),
    onError: (e) => toastError("Could not send that", e),
  });
}

export function useSync() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: () => api("post", "/api/sync"),
    onSuccess: invalidate,
    onError: (e) => toastError("Could not write queued edits", e),
  });
}

export function useSweep() {
  return useMutation({
    mutationFn: () => api("post", "/api/sweep"),
    onSuccess: () => toastDone("Checking every source"),
    onError: (e) => toastError("Could not start the sweep", e),
  });
}

export function useAcceptProposal() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (v: { id: string; comment: string; what?: string }) => api("post", "/api/review/{intent_id}/accept", { params: { intent_id: v.id }, json: { comment: v.comment } }),
    onSuccess: () => {
      invalidate();
      toastDone("Accepted");
    },
    onError: (e, v) => toastError(`Could not accept ${v.what ?? "that proposal"}`, e),
  });
}

/** Put a rejected proposal or a hidden failed edit back on the review list. */
export function useRestoreReview() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (id: string) => api("post", "/api/review/{intent_id}/restore", { params: { intent_id: id } }),
    onSuccess: () => {
      invalidate();
      toastDone("Restored");
    },
    onError: (e) => toastError("Could not restore that", e),
  });
}

/** Reject acts at once. The toast's Undo puts the proposal back. */
export function useRejectProposal() {
  const invalidate = useInvalidateAll();
  const restore = useRestoreReview();
  return useMutation({
    mutationFn: (v: { id: string; comment: string; what?: string }) =>
      api("post", "/api/review/{intent_id}/reject", { params: { intent_id: v.id }, json: { comment: v.comment } }),
    onSuccess: (_res, v) => {
      invalidate();
      // Undo restores the proposal. A reject comment already written to the task's Log as a note stays there.
      toastUndo("Rejected", () => restore.mutate(v.id));
    },
    onError: (e, v) => toastError(`Could not reject ${v.what ?? "that proposal"}`, e),
  });
}

/** Hide acts at once. The toast's Undo shows the failed edit again. */
export function useHideFailed() {
  const invalidate = useInvalidateAll();
  const restore = useRestoreReview();
  return useMutation({
    mutationFn: (v: { id: string; what?: string }) => api("post", "/api/review/failed/{intent_id}/hide", { params: { intent_id: v.id } }),
    onSuccess: (_res, v) => {
      invalidate();
      // Undo restores the proposal. A reject comment already written to the task's Log as a note stays there.
      toastUndo("Hidden", () => restore.mutate(v.id));
    },
    onError: (e, v) => toastError(`Could not hide ${v.what ?? "that edit"}`, e),
  });
}
