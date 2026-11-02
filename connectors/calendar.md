# Calendar

**Enabled when** `connectors.calendar.enabled` is true.
**`via`** says how to reach it:

- `google`: a Google Calendar MCP server (`list_events`, `search_events`, `get_event`).
- `glean`: no direct calendar tool. Query the search connector with `app: gcal`, e.g.
  `mcp__glean_default__search` with `app: gcal` and a date range. See
  `connectors/search.md`.

## What it's for

- **The sweep:** the next 7 days. Update task Logs with meetings that bear on them, and
  note attendees in `memory/people/`. Record health with
  `python3 bin/alfred_queue.py freshness calendar ok|error`.
- **A task overview:** look 7 days out. Surface meetings that look important or
  task-relevant: several attendees, a lead/1:1/review/decision in the title, a tie to an
  active task, or something flagged before.
- **Meeting-prep auto-complete:** `routines/recurring.md` marks a prep task done once
  its meeting has passed. Confirm here that the meeting actually happened.

## Read-only

The owner decides what matters on their calendar. This is a heads-up. Creating, moving or
responding to an event is an outbound write and needs an explicit yes.

## People

Attendee lists are a good source for `memory/people/`. Add a note for anyone new who
shows up on a meeting that matters.
