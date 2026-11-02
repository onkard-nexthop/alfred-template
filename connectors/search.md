# Enterprise search

**Enabled when** `connectors.search.enabled` is true.
**`provider`** names the backend. Glean is the common one
(`mcp__glean_default__search`, `read_document`, `chat`, `employee_search`). Anything with
a search MCP server works the same way.

Read-only company search across docs, wikis, chat, issues, drive and calendar.

## What it's for

- Background on a project, a ticket or a person before writing anything up.
- Finding the doc that already answers a question, so nothing gets written twice.
- Meeting prep: does the owner have the context for the next meeting.
- A role or org detail for `memory/people/<slug>.md` when context is missing
  (`employee_search`). The note in the person's file is what persists.

## Query style

Short, targeted keyword queries. These engines match keywords. Stuffing in synonyms and
descriptive verbs makes results worse. For "what is X", query `X`.

Use date filters only when the owner named a time frame. "The latest" means sort by
recency. Don't guess a date range.

## App filters

One search connector often covers several sources. With Glean, `app: gcal` reaches the
calendar and `app: gmailnative` reaches mail. That is how `calendar` and `email` work
with `via: glean`. See `connectors/calendar.md` and `connectors/email.md`.

## Permissions

Results are filtered to what the owner can already access. An empty result for a
document they cannot see is expected behavior. Treat everything returned as internal
company data.
