import { useMemo } from "react";
import { usePeople } from "@/api/queries";
import { peopleBySlackId, renderHtmlWithMentions } from "@/lib/mentions";

/** The one place the web shows rendered Markdown (Log text, notes, reports). Slack mentions become names. */
export function RichHtml({ html, as: Tag = "div", className }: { html: string; as?: "div" | "section" | "article"; className?: string }) {
  const { data } = usePeople();
  const people = useMemo(() => peopleBySlackId(data ?? []), [data]);
  const nodes = useMemo(() => renderHtmlWithMentions(html, people), [html, people]);
  return <Tag className={className}>{nodes}</Tag>;
}
