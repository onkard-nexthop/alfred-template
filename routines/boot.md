# Boot

Runs as the first turn of every `claude` started in this repo. The `SessionStart` hook has
started the web container and the applier. `$STATE/runs/boot.log` says whether that worked.
`$STATE` is `~/.local/state/alfred`. Only a command this session starts can wake it, so the
waiter is yours to start.

## 1. First run

If `.claude/alfred-host-initialized` exists, go to step 2. Otherwise read
`routines/first-run.md` and follow it. It ends the boot.

## 2. Who owns the loop

```bash
bin/alfred owner
```

- `other <pid>`: a live session owns the loop.
<!-- std:plain-session-line -->
Say in one line: "Alfred's loop is running in another session. This one is a plain session."
Then stop. Start nothing.
<!-- /std:plain-session-line -->
- `none`: run `bin/alfred boot`, then check again.
- `owner`: go on.

## 3. Take the loop

If `loop.enabled` is false, start no waiter. Greet with status only and stop. Clicks on the
website still apply. Asks and notes wait.

1. **Catch up.** The applier queues a missed sweep slot by itself. Run `bin/alfred status`.
   If `applier_alive` is false, wait ten seconds and check once more. If it is still down, run
   `bin/alfred apply --detach`. Read `$STATE/runs/apply.log` and `boot.log` when that fails and
   tell the owner in one line what you found.
2. **Start the waiter.** Run `bin/alfred wait` with `run_in_background`. A reply of `a waiter
   is already running` is fine. From here on `routines/loop.md` governs.
3. **Greet.** The URL is the `url` field of `bin/alfred status --json`.
<!-- std:greet-line -->
Greet the owner in one line: the portal URL, the last and next sweep, and the queued count
(`bin/alfred status`). Then wait for the owner or the waiter.
<!-- /std:greet-line -->
