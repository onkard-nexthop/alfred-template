import { storageKey } from "./storageKey";

const KEY = storageKey("sidebar");

/** True when the owner collapsed the sidebar last time. False when storage is missing or blocked. */
export function readCollapsed(): boolean {
  try {
    return localStorage.getItem(KEY) === "collapsed";
  } catch {
    return false;
  }
}

/** Remember the state. A blocked store changes nothing else. */
export function writeCollapsed(collapsed: boolean): void {
  try {
    if (collapsed) localStorage.setItem(KEY, "collapsed");
    else localStorage.removeItem(KEY);
  } catch {
    /* the page works without storage */
  }
}
