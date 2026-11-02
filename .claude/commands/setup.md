---
description: Reconfigure Alfred. Re-asks the first-run questions and updates config.yaml
argument-hint: "[identity|connectors|loop]"
---

Reconfigure Alfred.

If `.claude/alfred-host-initialized` is missing, this machine was never set up.
Say so in one line, follow `routines/first-run.md`, and stop.

Otherwise:

1. **Detect.** Run the detection in `routines/first-run.md` step 1, so the
   connector question reflects what works today.
2. **Ask.** Use the question block in `routines/first-run.md` step 3, minus the
   first project. Ask every question, with the current `config.yaml` values as
   the defaults. With `$ARGUMENTS`, ask only the named questions.
3. **Write `config.yaml` and nothing else.** Change only the keys whose answer
   changed. Edit one key at a time and keep the comments. Never touch `tasks/`,
   `journal/`, `memory/` or `projects/`. A reset is a separate, explicit
   request. It needs a confirmation that names what will be deleted. Commit
   `config.yaml` by path.
4. **Apply a loop change**, when `loop.enabled` or `loop.sweep_cron` changed.
   - **Turned on from off:** no session owns the loop yet. Run
     `routines/boot.md` steps 2 and 3 to take it. Stop here.
   - **Any other change:** act only in the session that owns the loop. That
     is the one whose own process is `owner_pid` in
     `python3 bin/alfred_queue.py loop`. Run `CronList`, and `CronDelete`
     every job whose prompt is `/alfred-sweep`. Then:
     - **Still on:** `CronCreate` with the new `loop.sweep_cron`, prompt
       `/alfred-sweep` and `recurring: true`. Record the next fire time:
       ```bash
       python3 bin/alfred_queue.py state next_sweep=$(python3 bin/alfred_queue.py next-sweep)
       ```
     - **Now off:** stop the waiter's background task. Clear the fire time
       with `python3 bin/alfred_queue.py state next_sweep=`. Website clicks
       still apply.

   In any other session, leave the cron job alone. Say the change takes
   effect when the loop session restarts.

Reply with what changed, one line per key.
