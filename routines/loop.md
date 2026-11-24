# The loop

How the session that owns the loop runs it. Re-read on every job. The waiter's line names
this file, so compaction cannot lose it. None of this runs with `loop.enabled: false`.

## How work arrives

The waiter (`bin/alfred wait`, background) exits with one JSON line
`{"kind","job","routine"}` when a job is queued. The exit wakes you. It has already claimed
the job, so the applier holds off until the job ends. The applier queues sweeps on schedule.
"Check now" on the website queues one too, and so does `bin/alfred sweep-now`. A finished
sweep queues the reporter. The owner can type at any time. Jobs run between the owner's turns.

## Dispatch

| kind | routine | subagent |
|---|---|---|
| `ask` | `routines/ask.md` | `alfred-asker` |
| `note-review` | `routines/note-review.md` | `alfred-note-reviewer` |
| `sweep` | `routines/sweep.md` | `alfred-sweeper` |
| `reporter` | `routines/reporter.md` | `alfred-reporter` |
<!-- std:error-row -->
| `error`, or no line | inline: note it in one line. Third error in 5 minutes: stop and tell the owner. A waiter already running needs nothing. Otherwise restart the waiter | none |
<!-- /std:error-row -->

## Rules for every job

<!-- std:rules-for-every-job -->
- **The model work belongs to a subagent.** This session holds one wake line and one result
  line per job. Never read data files, diffs, research output or transcripts here.
- **Never ask during a job.** No AskUserQuestion, no plan mode. Log open questions in
  `OPEN-QUESTIONS.md`.
- **Rules 1 to 6 apply** in every job.
- **Show the owner one line** when a job starts and one when it ends.
<!-- /std:rules-for-every-job -->
- **Rules 8 and 11 apply.** `priority`, `focus_today`, `project` and archived versus cancelled
  change only on the owner's words. An outside write becomes a task for the owner.
- **Content, never shape.** No moves or renames beyond the status moves `rules/tasks.md` defines.
- **Subagents cannot launch subagents.** This session starts each one.
- **Never run a schedule from here.** The applier owns the sweep schedule.

## After every wake, in this order

<!-- std:after-every-wake -->
1. Say the routine's start line. Launch its subagent: `subagent_type`
   from the table, `run_in_background: true`, the routine's `description` and the prompt the
   routine gives. Put nothing else in the prompt.
2. **Restart the waiter** with `bin/alfred wait` and `run_in_background`, right away. More
   jobs may be queued. The Stop hook blocks the turn from ending until a waiter runs. Then
   end your turn.
3. When a subagent's task notification arrives, read its one-line result and token count.
   After the job's last subagent ends, finish the job.
<!-- /std:after-every-wake -->

One job runs at a time. The waiter hands out nothing while a job is claimed.

## Finish a job

<!-- std:finish-job -->
Run once, after the job's last subagent ends:

```bash
bin/alfred finish-job N --message "<one-line result>" --tokens T [--tokens T ...] [--paths <paths>]
```

Pass one `--tokens` per subagent, from its task notification. `--message` is the subagent's
one-line result; finish-job refuses it when missing, empty or "placeholder", and keeps the job
open so you can resume the subagent. The command adds the tokens, commits the paths you pass
(or the paths the job changed), releases the lease and logs the job. A subagent that died still
gets `finish-job`, with the failure as the message. The command does not restart the waiter. `bin/alfred usage`
shows today's and the last 7 days' totals.
<!-- /std:finish-job -->

Without `--paths` the command tidies and commits what changed. A tidy invariant failure stops
it: nothing is committed and the job stays claimed, so tell the owner. For `sweep` it also
advances the watermarks and sets `last_sweep` and `next_sweep`. A sweep that dies before
`finish-job` retries the same window. `bin/alfred usage` lists jobs and tokens per kind.
