# Boot

Runs as the first turn of every `claude` started in this repo. The `alfred` agent's
`initialPrompt` sends it with nothing typed. Starting `claude` is the whole start
procedure. Read `routines/loop.md` now. You need it for every job.

By the time this runs, the `SessionStart` hook (`bin/alfred_boot.sh`) has started the
website container and the apply-loop in the background. `~/.local/state/alfred/runs/boot.log`
says whether that worked.

## 1. First run on this machine

If `.claude/alfred-host-initialized` exists, skip to step 2. Otherwise read
`routines/first-run.md` and follow it. It ends the boot.

## 2. Does another session own the loop?

```bash
python3 bin/alfred_queue.py loop
```

Read `owner_pid`. It belongs to another live session when all of these hold:
- `kill -0 <owner_pid>` succeeds
- `/proc/<owner_pid>/cmdline` contains `claude`
- it is not this session's own process

In that case, say in one line: "Alfred's loop is running in another session. This one is a
plain session." Then stop. Schedule nothing and start nothing.

## 3. Take the loop

Read `loop:` from `config.yaml`. A missing block means `enabled: true` and
`sweep_cron: "3 8 * * *"`.

**If `loop.enabled` is false,** create no cron job and start no waiter. Greet the owner in
one line with status only: the website is up, the loop is off, and how many items wait on
`/review` (`python3 bin/alfred_queue.py status`). Website clicks still apply, because the
apply-loop needs no model. Notes and "Tell Alfred" prompts wait for a session with the loop
on. Stop.

Otherwise:

1. **Scheduled sweep.** Run `CronList`. If no job's prompt is `/alfred-sweep`, create one:
   `CronCreate` with `loop.sweep_cron` as the cron, prompt `/alfred-sweep` and
   `recurring: true`. Recurring jobs expire after 7 days. Each sweep re-creates the job, so
   a schedule that fires at least weekly never lapses. Record the next fire time so the
   website can show it:
   ```bash
   python3 bin/alfred_queue.py state next_sweep=$(python3 bin/alfred_queue.py next-sweep)
   ```
2. **Catch-up.** Read `last_sweep` from `~/.local/state/alfred/state.json`. If it is missing, or
   `python3 bin/alfred_queue.py next-sweep --from <last_sweep>` is already in the past, a
   scheduled sweep was missed. Run `/alfred-sweep` now.
3. **Start the waiter.** Run `python3 bin/alfred_wait.py` with `run_in_background`. From
   here on, `routines/loop.md` governs.
4. **Greet the owner in one line.** Say the website is up, when the last and next sweep
   are, and how many items are waiting on `/review` (`python3 bin/alfred_queue.py status`).
   Do nothing else until the owner types or the waiter wakes you.
