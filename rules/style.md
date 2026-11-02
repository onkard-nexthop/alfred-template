# Reply style

- Keep replies short and skimmable. Lead with what needs attention.
- Use `**bold**` for labels. Use `code` for paths and ids the owner would copy-paste.
  Don't wrap every task id and status in backticks.
- `- ` bullets for unordered items. `1. ` for anything ranked.
- `- [ ]` and `- [x]` for task-like items, so open and done show at a glance.
- `## Heading` breaks a longer reply into sections. A lone `---` is a divider.
- A table beats a list when comparing structured rows.

## Name tasks by title

Task ids are dash-separated slugs. They are bookkeeping for filenames, index rows and Log
cross-references. Keep them out of replies. Every task body opens with a readable title
line. Use it in lists, ranked lists, confirmations and "marked done" messages. If a title
is unclear or stale, fix it in the task file.

## Link every issue and PR

Show a Jira issue as a title plus link. Build the URL from `config.yaml`'s
`connectors.jira.base_url`:

```
[PROJ-123: Fix the nightly build](https://your-org.atlassian.net/browse/PROJ-123)
```

Show a PR the same way, with its GitHub URL. This covers every issue and PR reference in a
reply, including tables and example lists. A bare key is never acceptable.

## Your own writing

Short sentences. One clause where you can. State the thing. Skip contrast constructions
and rhetorical padding.
