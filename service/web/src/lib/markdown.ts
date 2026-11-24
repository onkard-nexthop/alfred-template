/** Remove HTML comments, including one that never closes. Bots hide state in them. */
export function stripHtmlComments(text: string): string {
  return text.replace(/<!--[\s\S]*?(?:-->|$)/g, "").trim();
}

/** Rough count of the lines a block takes on screen. A long line counts as several. */
export function estimateLines(text: string, charsPerLine = 90): number {
  return text.split("\n").reduce((n, line) => n + Math.max(1, Math.ceil(line.length / charsPerLine)), 0);
}
