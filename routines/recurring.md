# Recurring reminders

`config.yaml`'s `recurring:` list defines repeating items (daily or weekly, with a weekday;
`weekday: 0` is Monday). The `alfred-sweeper` subagent runs this routine every morning. Run it by hand when the owner asks. Every run is idempotent.
Read `rules/tasks.md` before you create or close a task, unless you already have.

For each entry, compute the current period. If no task exists for that period, create one
with the id `<slugified-title>-<period>`, using the entry's `project`. The id is all lowercase, so a weekly period reads `2026-w41`. The applier rejects
a capital letter. Daily items get today as their deadline. Weekly ones get none.

- **Daily means each weekday.** Materialize Monday through Friday. Skip Saturday and
  Sunday.
- **Weekly is keyed to the ISO week**, such as `2026-W37`, written `2026-w37` in the id.

## Superseded instances move to done

Once a new period's instance exists, close the prior period's instance. Set
`status: done` and `completed:`, add a Log line (`superseded by <new id>` when it was
not finished), and `git mv` it to `tasks/done/YYYY/MM/`. Never delete it (rule 2).

## Check every weekly entry, whatever day it is

Look at every weekly entry's current ISO-week instance on any day. If it is missing and
its weekday has passed, materialize it anyway. Date it for the weekday it was meant for and
add a Log note that it was created late. If its weekday has not arrived, do nothing yet.

## Meeting-prep priority

The meeting-prep entries are the ones in `config.yaml` with `meeting_prep: true`.
On creation, a meeting-prep task gets `focus_today` set to
the meeting day and `priority: 1`. This is a standing rule from the owner, so it counts as the owner's
words under rule 8.

## Meeting preps close once the meeting has happened

When a meeting-prep task's meeting date is in the past, close it without waiting for
the owner. Check the calendar first (`mcp__claude_ai_Google_Calendar__list_events`) to confirm
the meeting happened. Log the confirmation in the task, then move it to `tasks/done/`.

When a missed weekly meeting-prep instance has to be materialized late, create it already
`status: done`. It records the miss, and there is nothing left to prep.
