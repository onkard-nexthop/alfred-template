/** Unsent note text, kept per task id so stepping to another task and back does not lose it.
 * Memory is the source. sessionStorage mirrors it, and every storage call may throw. */
const drafts = new Map<string, string>();
const KEY = "alfred.noteDraft.";

export function getDraft(id: string): string {
  const mem = drafts.get(id);
  if (mem !== undefined) return mem;
  try {
    return sessionStorage.getItem(KEY + id) ?? "";
  } catch {
    return "";
  }
}

export function setDraft(id: string, text: string): void {
  if (!text) return clearDraft(id);
  drafts.set(id, text);
  try {
    sessionStorage.setItem(KEY + id, text);
  } catch {
    /* storage is off or full: the memory copy still works */
  }
}

export function clearDraft(id: string): void {
  drafts.delete(id);
  try {
    sessionStorage.removeItem(KEY + id);
  } catch {
    /* nothing to clear */
  }
}
