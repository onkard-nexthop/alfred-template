# Slack

**Enabled when** `connectors.slack.enabled` is true.
**Needs** a Slack MCP server in the session: `slack_search_public_and_private`,
`slack_read_channel`, `slack_read_thread`, `slack_search_users` and friends.

Direct Slack tools give richer results for recent and DM activity than a search
connector's Slack coverage. Prefer them for the sweep and the activity report.

## Sweep

`slack_search_public_and_private` with `from:me` and `to:me`, scoped to the window: since
`last_sweep` for the sweep, the day for the activity report. Read threads for anything
that looks like a commitment, a new to-do or a decision. Record health with
`python3 bin/alfred_queue.py freshness slack ok|error`.

## Permission

`slack_search_public_and_private` asks for the user's go-ahead in its own tool
description. The owner turning this connector on, or asking you to check their Slack,
is that go-ahead.

Sending a message is an outbound write. It needs an explicit yes, with the exact text
shown first. A loop job never sends one. AGENTS.md rule 6.

## People

Record a Slack user ID (`<@U…>`) verbatim in the person's `memory/people/<slug>.md`
whenever you see one. Nothing else resolves display names back to IDs later.
