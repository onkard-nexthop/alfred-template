"""Markdown rendering.

Everything here is pure: text in, text out. The filesystem and frontmatter
live in store.py.
"""
from __future__ import annotations

import re

import markdown

_MD_EXTENSIONS = ["fenced_code", "tables", "sane_lists", "toc", "nl2br"]

# `**Status:** draft` on its own line, directly under the report title. The
# Daily Activity Report routine promises to keep this shape; the banner depends
# on it.
_STATUS_RE = re.compile(r"^\*\*Status:\*\*\s*(.+?)\s*$", re.MULTILINE)

_LIST_ITEM_RE = re.compile(r"^\s{0,3}(?:[-*+]|\d{1,3}[.)])\s+\S")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")


def loosen_lists(text: str) -> str:
    """Put a blank line before a list that follows a paragraph directly.

    Python-Markdown only starts a list after a blank line, so "Summary:" with
    "- one" on the next line rendered as one paragraph of bare "- " lines. Logs
    and descriptions are written that way all the time. Fenced code is left
    alone.
    """
    out: list[str] = []
    fenced = False
    prev = ""
    for line in text.split("\n"):
        if _FENCE_RE.match(line):
            fenced = not fenced
        elif (not fenced and _LIST_ITEM_RE.match(line) and prev.strip()
              and not _LIST_ITEM_RE.match(prev) and not prev.startswith((" ", "\t"))
              and not prev.lstrip().startswith(("|", ">", "#"))):
            out.append("")
        out.append(line)
        prev = line
    return "\n".join(out)


def to_html(text: str) -> str:
    """Render Markdown to HTML."""
    return markdown.markdown(loosen_lists(text), extensions=_MD_EXTENSIONS)


_WRAP_RE = re.compile(r"\A<p>(.*)</p>\Z", re.DOTALL)


def to_inline_html(text: str) -> str:
    """Render a short fragment without its wrapping paragraph.

    For things that sit inside a line of layout — a Log entry in the task
    page's timeline. Rendering those as escaped plain text silently dropped
    every link they contained, which is most of what a Log entry is for.
    """
    html = markdown.markdown(text, extensions=_MD_EXTENSIONS).strip()
    match = _WRAP_RE.match(html)
    return match.group(1) if match else html


# Link text may hold one level of brackets: `[PROJ-1: [area] Fix it](url)` is
# how a ticket title reads once it is pasted into a link.
_MD_LINK_RE = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])+)\]\([^)\s]*\)")
_MD_EMPH_RE = re.compile(r"(\*\*|__|\*|_|`)")


def strip_markdown(text: str) -> str:
    """Readable plain text from an inline markdown fragment.

    Task titles are written with links in them — `[app#30506](https://…) —
    [common] add …` — and every template escaped that, so the raw brackets and
    the whole URL showed up on screen. Where the title is itself a link to the
    task, nesting real anchors inside it is invalid HTML, so the board shows the
    link *text* and the row stays one click target.
    """
    out = _MD_LINK_RE.sub(r"\1", text)
    out = _MD_EMPH_RE.sub("", out)
    return re.sub(r"\s+", " ", out).strip()


def title_of(body: str, fallback: str = "") -> str:
    """The first meaningful line of a task body is its human-readable title.

    Headings, blockquotes and list markers are stripped so a body that opens
    with `# Something` still gives a clean title.
    """
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"^[>*\-+]\s+", "", line)
        line = line.strip()
        if line and not line.startswith("---"):
            return line
    return fallback


def extract_status(text: str) -> tuple[str, str, str]:
    """Pull the `**Status:**` line out of a report.

    Returns (kind, label, body_without_status_line) where kind is one of
    draft / approved / auto-approved / unknown and drives the banner colour.
    """
    match = _STATUS_RE.search(text)
    if not match:
        return "unknown", "", text
    label = match.group(1).strip()
    lowered = label.lower()
    if "auto-approved" in lowered:
        kind = "auto-approved"
    elif "approved" in lowered:
        kind = "approved"
    elif "draft" in lowered:
        kind = "draft"
    else:
        kind = "unknown"
    body = text[: match.start()] + text[match.end():]
    return kind, label, body


def split_references(html: str) -> tuple[str, str]:
    """Separate a trailing `## References` section so it can render muted.

    Returns (body_html, references_html). No References heading yields
    (html, "").
    """
    match = re.search(r"<h2[^>]*>\s*References\s*</h2>", html, re.IGNORECASE)
    if not match:
        return html, ""
    return html[: match.start()], html[match.end():]


# --------------------------------------------------------------------------
# autolinking
#
# `rules/style.md` is emphatic that a Jira issue or a PR is never shown as a
# bare key — "ALWAYS give me links", repeated after the owner had to ask twice. The
# rendered pages were breaking that rule for everything written as plain text in
# a task body, which is most of it: `PROJ-5411` and `app#27158` are how you
# actually type them into a Log line.
#
# Done after Markdown rather than before, so a link that is already a link stays
# untouched. Text inside <a>, <code> and <pre> is skipped: a ticket key quoted
# in a code block is being shown, not referenced.
# --------------------------------------------------------------------------

_TAG_RE = re.compile(r"(<[^>]+>)")
_SKIP_TAGS = ("a", "code", "pre", "textarea", "script", "style")

_BARE_URL_RE = re.compile(r"(?<![\"'=>])\bhttps?://[^\s<>\"')\]]+[^\s<>\"')\].,;:!?]")
def _pr_re(repos: tuple[str, ...]) -> re.Pattern[str]:
    """`app#123`, `app-config#45` — how PRs get typed into a Log line.

    Restricted to known repos on purpose. A general `word#number` pattern also
    matched `build#3`, which is a build number, and turned it into a link to a
    repo that does not exist.
    """
    if not repos:
        return re.compile(r"(?!x)x")
    ordered = sorted(repos, key=len, reverse=True)  # longest first: app-config before app
    return re.compile(r"(?<![\w/#-])(" + "|".join(re.escape(r) for r in ordered) + r")#(\d{1,7})\b")


def _jira_re(keys: tuple[str, ...]) -> re.Pattern[str]:
    if not keys:
        return re.compile(r"(?!x)x")  # matches nothing
    return re.compile(r"(?<![\w-])(" + "|".join(re.escape(k) for k in keys) + r")-(\d{1,7})\b")


def autolink(html: str, jira_base: str = "", jira_keys: tuple[str, ...] = (),
             github_org: str = "", github_repos: tuple[str, ...] = ()) -> str:
    """Turn bare URLs, Jira keys and PR refs in `html` into links.

    Operates on text nodes only, tracking which element it is inside, so it
    cannot nest an <a> inside an <a> or rewrite an attribute value.
    """
    jira_pattern = _jira_re(jira_keys)
    pr_pattern = _pr_re(github_repos)
    depth = 0
    out: list[str] = []

    for token in _TAG_RE.split(html):
        if token.startswith("<") and token.endswith(">"):
            name = token[1:].lstrip("/").split(None, 1)[0].rstrip(">/").lower()
            if name in _SKIP_TAGS:
                depth += -1 if token.startswith("</") else 1
                depth = max(depth, 0)
            out.append(token)
            continue
        if depth or not token:
            out.append(token)
            continue

        text = _BARE_URL_RE.sub(
            lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>', token)
        if jira_base and jira_keys:
            base = jira_base.rstrip("/")
            text = jira_pattern.sub(
                lambda m: f'<a class="xref jira" data-ref="{m.group(0)}"'
                          f' href="{base}/browse/{m.group(0)}">{m.group(0)}</a>',
                text)
        if github_org and github_repos:
            text = pr_pattern.sub(
                lambda m: f'<a class="xref pr" data-ref="{m.group(0)}"'
                          f' href="https://github.com/{github_org}/{m.group(1)}/pull/{m.group(2)}">'
                          f'{m.group(0)}</a>',
                text)
        out.append(text)

    return "".join(out)
