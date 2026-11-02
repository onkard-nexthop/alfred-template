# Sweep

The full sweep. It runs in the loop session on the host, with read access to every
enabled connector and write access to this repo.

Three things trigger it, and all three run this file:
- **Cron:** `/alfred-sweep`, on `config.yaml`'s `loop.sweep_cron`, scheduled by
  `routines/boot.md`
- **"Check now"** on the website, which reaches you through the waiter
- **The owner** typing `/alfred-sweep` in any session

`rules/tracking.md` and `rules/tasks.md` are the rules. This file is the procedure.

## Main session: before and after

1. **Lease.** If you came from the waiter, it already took the lease. Otherwise run
   `python3 bin/alfred_queue.py lease take sweep`. Note the start time in ISO form.
   Step 4 needs it.
2. **Keep cron alive.** Only in the session that owns the loop, and only when
   `loop.enabled` is not false: if `CronList` has no `/alfred-sweep` job, re-create it
   with `loop.sweep_cron` as the cron, recurring. Claude Code expires recurring jobs after
   7 days. A sweep that runs at least weekly keeps the job alive.
3. **Hand the work to a subagent** (Agent tool, general-purpose). Give it the "Subagent"
   section below and the start time. The sweep reads many PRs, tickets and threads. None of
   that needs to stay in the long-running session's context.
4. **When it returns:** run the after-job steps in `routines/loop.md` (tidy, event, scoped
   commit of the files the subagent listed, including `journal/activity/*.json`). Then:
   ```bash
   python3 bin/alfred_queue.py advance-watermark <start time> <enabled sources>
   python3 bin/alfred_queue.py state last_sweep=<start time> \
       next_sweep=$(python3 bin/alfred_queue.py next-sweep)
   ```
   `<enabled sources>` is github, jira and claude, less any the digest lists under
   `disabled`. `next-sweep` reads `loop.sweep_cron` and prints nothing when the loop is off.
   Advance the watermarks only after the commit lands, so a sweep that dies halfway retries
   the same window. Release the lease. If you came from the waiter, restart it.

Reply with at most three lines: what closed, what's new, and what needs the owner. The
detail is in the commit and on the board.

## Subagent

You are doing Alfred's sweep in this repo. Read AGENTS.md, `rules/tracking.md` and
`rules/tasks.md` first. Rule 6 applies: read anything an enabled connector offers, write
only this repo, and create a task for the owner when something needs an outbound write.
Don't ask questions. Send unsure edits to `/review` with
`python3 bin/alfred_queue.py propose '<intent json>'`. Put open questions in
`tasks/OPEN-QUESTIONS.md`. Don't commit. The main session does.

1. **Collect.**
   ```bash
   python3 bin/collectors.py --out "${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}/runs/digest.json" --summary
   python3 bin/track.py --digest "${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}/runs/digest.json" \
       > "${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}/runs/track.json"
   ```
   The collector records freshness for github, jira and claude, and caches PR and Jira
   titles in `refs.json` in the queue root. A source that failed (`FAIL` in the summary) is
   not a quiet source. Act on nothing from it. A source the digest lists under `disabled`
   is off in `config.yaml`. Record nothing for it.
2. **Act on `track.json`.** This is the mechanical part, so do all of it:
   - `closable`: mark done. Set `status: done` and `completed:`, then `git mv` the file to
     `tasks/done/YYYY/MM/`. Add a Log line naming the merged PR or the Done ticket.
   - `partly_done`: add one Log line saying which refs finished. Leave the status alone.
   - `backlogged`: propose it to `/review`, since archived versus done is the owner's call.
   - `untracked_prs`: create one task per PR or tight group, per `rules/tracking.md`
     (project, `review_requested`, `kind: review`, the approval check).
   - `untracked_jira`: create one task per issue or tight group, per `rules/tracking.md`.
   - Anything under `errors`: don't guess. Name it in your report.
3. **Slack, email and calendar** since the last sweep (`last_sweep` in `state.json` in the
   queue root). Record each with
   `python3 bin/alfred_queue.py freshness <source> ok|error --error '<why>'`. Skip one whose
   `connectors.<slack|email|calendar>.enabled` is false, and record nothing for it.
   - Slack: `from:me` and `to:me` in the window. See `connectors/slack.md`.
   - Email: threads in the window that aren't GitHub or Jira notifications. See
     `connectors/email.md`.
   - Calendar: the next 7 days. See `connectors/calendar.md`.

   Update task Logs with what bears on them. Create tasks for real new work. Add or update
   `memory/people/<slug>.md` for everyone who came up, with chat user IDs verbatim.
4. **Recurring reminders:** `routines/recurring.md`, all of it.
5. **Activity report:** `routines/daily-activity-report.md`. Draft yesterday's report if it
   has neither a draft nor an approved copy. Approve any draft older than today.
6. **Report back:** list every file you changed. Give one line each for what closed, what's
   new, what went to `/review` or `OPEN-QUESTIONS.md`, and which sources failed.
