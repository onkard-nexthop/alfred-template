# Email

**Enabled when** `connectors.email.enabled` is true.
**`via`** says how to reach it:

- `gmail`: a Gmail MCP server (`search_threads`, `get_thread`, `get_message`).
- `glean`: query the search connector with `app: gmailnative`. See
  `connectors/search.md`.

## What it's for

- **The sweep:** threads since `last_sweep` that aren't GitHub or Jira notifications.
  Record health with `python3 bin/alfred_queue.py freshness email ok|error`.
- **The Daily Activity Report:** the day's mail.

Look for commitments, decisions and new to-dos. Most mail is none of those. Skip
newsletters, automated notifications and CI noise entirely. When a same-day filter
(`updated: today`) comes back suspiciously thin, widen it to `past_week` and filter
client-side.

## Read-only

Sending, replying, forwarding, labelling and trashing are all outbound writes. Each needs
the owner's explicit yes first, with the exact content shown. A loop job never does any of
them. AGENTS.md rule 6.

Drafting is fine to offer. Sending waits until the owner says so.
