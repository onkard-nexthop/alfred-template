/**
 * The API names a project's colour as a hue word (see PROJECT_HUES in store.py). Several of
 * those words are not CSS colours, and the CSS ones are too dark on the dark theme. These
 * mid-tone values read on both themes. An unknown word falls back to muted grey.
 */
const HUES: Record<string, string> = {
  indigo: "#6366f1",
  teal: "#14b8a6",
  amber: "#f59e0b",
  rose: "#f43f5e",
  violet: "#8b5cf6",
  green: "#22c55e",
  sky: "#0ea5e9",
  orange: "#f97316",
  pink: "#ec4899",
  lime: "#84cc16",
  gray: "#9ca3af",
};

export function hueColor(name: string | null | undefined): string {
  return HUES[(name ?? "").toLowerCase()] ?? HUES.gray;
}
