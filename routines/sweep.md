# Sweep

The waiter's line is `{"kind":"sweep","job":N,"routine":"routines/sweep.md"}`.

A sweep collects GitHub, Jira, the Claude transcripts, Slack, email and calendar. It closes
finished tasks, files new ones, updates people and runs the recurring reminders. The applier
queues one per `loop.sweep_cron` slot. "Check now" on the website and `bin/alfred sweep-now`
queue one by hand. A finished sweep queues the reporter job by itself.

## Run it

- Start line: `Sweep (job N)`. `description`: `sweep`.
- Launch one `alfred-sweeper`. Prompt: `Sweep.` Launch nothing else. The reporter has its own job.

## When it ends

- Say at most three lines from the sweeper's result: what closed, what is new, what needs the owner.
- Finish with `finish-job` as `routines/loop.md` says. Use
  `--message "[loop] sweep: <the sweeper's counts>"`.
