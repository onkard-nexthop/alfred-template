import { storageKey } from "./storageKey";

const KEY = storageKey("hint");

/** True once the owner dismissed the first-visit hint. False when storage is missing or blocked. */
export function readHintDismissed(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** Remember the dismissal. A blocked store changes nothing else. */
export function writeHintDismissed(): void {
  try {
    localStorage.setItem(KEY, "1");
  } catch {
    /* the page works without storage */
  }
}
