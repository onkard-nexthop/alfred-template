import { useEffect, useRef } from "react";

/**
 * The one place that binds keys. Rules follow docs/shortcuts.md section 2.
 *
 * Key specs: "j", "?", "g h" (a sequence), "mod+k", "mod+enter", "escape", "arrowdown".
 * `mod` is Cmd or Ctrl. Specs starting with `mod+`, and "escape", work in text fields and
 * under an open dialog. All others are ignored there.
 */
export interface Binding {
  keys: string;
  /** Return false to leave the key's default action alone. */
  run: (e: KeyboardEvent) => boolean | void;
}

const SEQUENCE_MS = 1200;

const registry = new Set<{ current: Binding[] }>();
let pendingKey = "";
let pendingAt = 0;

/** True when focus is in a text field, select or contenteditable. */
export function isTyping(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  if (el.isContentEditable) return true;
  if (el instanceof HTMLInputElement) return !["checkbox", "radio", "button", "submit"].includes(el.type);
  return el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement;
}

/** True while a modal dialog is open. Radix marks it with role and data-state. */
function modalOpen(): boolean {
  return !!document.querySelector('[role="dialog"][data-state="open"], [role="alertdialog"][data-state="open"]');
}

function all(): Binding[] {
  const out: Binding[] = [];
  for (const r of registry) out.push(...r.current);
  return out;
}

function runFirst(list: Binding[], spec: string, e: KeyboardEvent): boolean {
  const hit = list.find((b) => b.keys.toLowerCase() === spec);
  if (!hit) return false;
  if (hit.run(e) === false) return false;
  e.preventDefault();
  return true;
}

function onKeyDown(e: KeyboardEvent): void {
  if (e.isComposing) return;
  const key = e.key.toLowerCase();
  const mod = e.metaKey || e.ctrlKey;
  const list = all();

  if (mod && !e.altKey) {
    if (runFirst(list, `mod+${key}`, e)) pendingKey = "";
    return;
  }

  if (key === "escape") {
    pendingKey = "";
    // A Radix overlay that closed itself has already called preventDefault.
    if (e.defaultPrevented) return;
    if (isTyping(e.target)) {
      (e.target as HTMLElement).blur();
      return;
    }
    runFirst(list, "escape", e);
    getSelection()?.removeAllRanges();
    return;
  }

  if (isTyping(e.target) || mod || e.altKey) return;
  // Enter and Space on a focused button, link or summary belong to that control.
  if ((key === "enter" || key === " ") && e.target instanceof Element && e.target.closest("button, a[href], summary")) return;
  if (modalOpen()) return;

  if (pendingKey && Date.now() - pendingAt < SEQUENCE_MS) {
    const first = pendingKey;
    pendingKey = "";
    runFirst(list, `${first} ${key}`, e);
    return;
  }
  pendingKey = "";
  if (list.some((b) => b.keys.toLowerCase().startsWith(`${key} `))) {
    pendingKey = key;
    pendingAt = Date.now();
    return;
  }
  runFirst(list, key, e);
}

/** Bind keys while the component is mounted. The latest `bindings` always apply. */
export function useHotkeys(bindings: Binding[]): void {
  const ref = useRef(bindings);
  ref.current = bindings;
  useEffect(() => {
    if (registry.size === 0) addEventListener("keydown", onKeyDown);
    registry.add(ref);
    return () => {
      registry.delete(ref);
      if (registry.size === 0) {
        removeEventListener("keydown", onKeyDown);
        pendingKey = "";
      }
    };
  }, []);
}
