# Reply style

- Keep replies short and skimmable. Lead with what needs attention.
- Use `**bold**` for labels. Use `code` for paths and ids the owner would copy-paste. Don't wrap
  every task id and status in backticks.
- `- ` bullets for unordered items. `1. ` for anything ranked.
- `- [ ]` and `- [x]` for task-like items, so open and done show at a glance.
- `## Heading` breaks a longer reply into sections. A lone `---` is a divider.
- A table beats a list when comparing structured rows.

## Name tasks by title

Task ids are dash-separated slugs. They are bookkeeping for filenames, index rows and Log
cross-references. Keep them out of replies. Every task body opens with a readable title
line. Use it in lists, ranked lists, confirmations and "marked done" messages. If a title
is unclear or stale, fix it in the task file.

## Link every Jira and GitHub item

Show a Jira issue as a title plus link:
`[PROJ-123: Fix the nightly build](<jira base_url>/browse/PROJ-123)`, with `base_url` from
`connectors.jira.base_url` in `config.yaml`.
This covers every Jira and GitHub reference in a reply, including tables and example
lists. A bare key is never acceptable.

<!-- std:writing-style -->
## Your own writing

Short sentences. One clause where possible. State the thing. Skip contrast constructions
such as "X, not Y", "rather than" and "instead of". No padding, no preamble, no sign-off.
Comments in code are modest. Lead replies with the answer.
<!-- /std:writing-style -->
