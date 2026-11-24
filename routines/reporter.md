# Reporter

The waiter's line is `{"kind":"reporter","job":N,"routine":"routines/reporter.md"}`. A
finished sweep queues it. The subagent follows `routines/daily-activity-report.md`.

## Run it

- Start line: `Report (job N)`. `description`: `report`.
- Launch one `alfred-reporter`. Prompt: `Report.`

## When it ends

- Say one line: the dates drafted and the dates auto-approved.
- Finish with `finish-job` as `routines/loop.md` says. Use
  `--message "[loop] report: <the result's line>"`.
