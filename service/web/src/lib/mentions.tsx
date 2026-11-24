import { createElement, Fragment, type ReactNode } from "react";
import { Link } from "react-router";

/** What the renderer needs to know about a person: the name to show and the People page slug. */
export type PersonRef = { name: string; slug: string };
export type PeopleBySlackId = ReadonlyMap<string, PersonRef>;

const MENTION_RE = /<@([A-Z0-9]{5,})(?:\|([^<>]*))?>/g;

export function peopleBySlackId(rows: ReadonlyArray<{ slack_id: string; name: string; slug: string }>): PeopleBySlackId {
  const map = new Map<string, PersonRef>();
  for (const p of rows) if (p.slack_id) map.set(p.slack_id, { name: p.name, slug: p.slug });
  return map;
}

/** Turn the Slack mentions in one piece of plain text into nodes. No HTML is ever built. */
export function mentionNodes(text: string, people: PeopleBySlackId, link = true): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(MENTION_RE)) {
    const at = m.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    const id = m[1];
    const person = people.get(id);
    if (!person) {
      out.push(
        <span key={key++} className="text-muted-foreground" title={m[2] || undefined}>
          @{id}
        </span>,
      );
    } else if (link) {
      out.push(
        <Link key={key++} to={`/people/${person.slug}`}>
          {person.name}
        </Link>,
      );
    } else {
      out.push(person.name);
    }
    last = at + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const TAGS = new Set([
  "a", "p", "br", "hr", "em", "strong", "b", "i", "u", "s", "del", "code", "pre", "blockquote", "ul", "ol", "li",
  "h1", "h2", "h3", "h4", "h5", "h6", "table", "thead", "tbody", "tr", "th", "td", "img", "span", "div", "sup",
  "sub", "details", "summary", "kbd", "mark",
]);
const VOID = new Set(["br", "hr", "img"]);
const SKIP = new Set(["script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math"]);
const SAFE_URL = /^(?:https?:|mailto:|[/#?]|[^:]*$)/i;

function attrsOf(el: Element, key: number): Record<string, unknown> {
  const props: Record<string, unknown> = { key };
  for (const { name, value } of Array.from(el.attributes)) {
    if (name === "class") props.className = value;
    else if (name === "id" || name === "title" || name === "alt") props[name] = value;
    else if ((name === "href" || name === "src") && SAFE_URL.test(value.trim())) props[name] = value;
    else if (name === "colspan") props.colSpan = Number(value) || undefined;
    else if (name === "rowspan") props.rowSpan = Number(value) || undefined;
  }
  return props;
}

function convert(node: Node, people: PeopleBySlackId, plain: boolean, key: number): ReactNode {
  if (node.nodeType === 3) {
    return <Fragment key={key}>{mentionNodes(node.textContent ?? "", people, !plain)}</Fragment>;
  }
  if (node.nodeType !== 1) return null;
  const el = node as Element;
  const tag = el.tagName.toLowerCase();
  if (SKIP.has(tag)) return null;
  // Mentions in a code block stay literal. Inline code and links show the name, with no nested link in a link.
  const inCode = tag === "pre";
  const kids = inCode
    ? [el.textContent]
    : Array.from(el.childNodes).map((c, i) => convert(c, people, plain || tag === "a", i));
  if (!TAGS.has(tag)) return <Fragment key={key}>{kids}</Fragment>;
  const props = attrsOf(el, key);
  return VOID.has(tag) ? createElement(tag, props) : createElement(tag, props, ...kids);
}

const escapeRe = (t: string) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const MENTION_ONLY_RE = /^\s*<@([A-Z0-9]{5,})(?:\|[^<>]*)?>\s*$/;
const INLINE_HOLDERS = new Set(["code", "span", "kbd"]);

/**
 * "Sam Rivera (<@U…>)" names the person twice. When the parenthesised mention belongs to the
 * person named just before it, the parentheses and the second name are dropped. The text is
 * rewritten so the one remaining mention shows the linked name. This edits the parsed copy only.
 */
function collapseNamedMentions(parent: Node, people: PeopleBySlackId): void {
  const kids = Array.from(parent.childNodes);
  for (let i = 0; i < kids.length; i++) {
    const node = kids[i];
    if (node.nodeType === 1) {
      collapseNamedMentions(node, people);
      continue;
    }
    if (node.nodeType !== 3) continue;
    let text = node.textContent ?? "";
    // Bare: the whole sequence sits in one text node.
    if (text.includes("(<@")) {
      for (const [id, person] of people) {
        const re = new RegExp(`(?<!\\w)${escapeRe(person.name)}\\s?\\(<@${id}(?:\\|[^<>]*)?>\\)`, "gi");
        text = text.replace(re, `<@${id}>`);
      }
      node.textContent = text;
    }
    // Across nodes: text ending in "Name (", a code or span holding only the mention, text starting ")".
    const holder = kids[i + 1];
    const after = kids[i + 2];
    if (holder?.nodeType !== 1 || after?.nodeType !== 3) continue;
    if (!INLINE_HOLDERS.has((holder as Element).tagName.toLowerCase())) continue;
    const id = MENTION_ONLY_RE.exec(holder.textContent ?? "")?.[1];
    const person = id ? people.get(id) : undefined;
    if (!id || !person || !(after.textContent ?? "").startsWith(")")) continue;
    const head = new RegExp(`(?<!\\w)${escapeRe(person.name)}\\s?\\($`, "i");
    if (!head.test(text)) continue;
    node.textContent = text.replace(head, `<@${id}>`);
    after.textContent = (after.textContent ?? "").slice(1);
    parent.removeChild(holder);
  }
}

/** Server-rendered Markdown HTML as React nodes, with Slack mentions linked to People pages. */
export function renderHtmlWithMentions(html: string, people: PeopleBySlackId): ReactNode {
  const doc = new DOMParser().parseFromString(html, "text/html");
  collapseNamedMentions(doc.body, people);
  return Array.from(doc.body.childNodes).map((n, i) => convert(n, people, false, i));
}
