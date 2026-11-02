# The loop

How the session that owns Alfred's loop runs it. `routines/boot.md` starts the loop. Read
this file at boot and on every wake. The waiter's JSON line names it, so compaction cannot
lose it.

None of this runs when `config.yaml` sets `loop.enabled: false`.

## Two ways work arrives

- **The waiter** (`bin/alfred_wait.py`, a background command) exits when the website has
  something for you. Claude Code wakes the idle session with its output: one JSON line. The
  waiter already took the lease (`busy.json` in the queue root), so the apply-loop holds
  off until you finish.
- **Cron** fires `/alfred-sweep` on `loop.sweep_cron`, from the job `routines/boot.md`
  created. It runs `routines/sweep.md`.

The owner can type to you at any time. Jobs run between the owner's turns and never
interrupt one.

## Dispatch on the waiter's line

Read the routine the line names.

| `kind` | Do |
|---|---|
| `ask` | `routines/ask.md` |
| `notes` | `routines/note-review.md` |
| `sweep` | `routines/sweep.md` ("Check now" on the website) |
| `recover_dirty` | See below |
| `error` | Note it in one line. On the third error in 5 minutes, stop and tell the owner, since something is broken. Otherwise restart the waiter. |
| *(no line)* | The waiter died. Treat it as `error`: release a held lease if the tree is clean, then restart the waiter. |

**`recover_dirty`** means the last job stopped mid-edit: the lease file remained and the
tree has uncommitted changes. Run `git status` and `git diff`.
- If the changes are that job's unfinished work, finish it and commit.
- If they are not yours (the owner is editing in another terminal), leave them. Run
  `python3 bin/alfred_queue.py lease release` and restart the waiter. It waits for a
  clean tree.

## Standing rules for every job

- **Never ask during a job.** Nobody may be watching. Don't use AskUserQuestion or plan
  mode. File what needs the owner's decision:
  - an edit you are unsure of goes to `/review` with
    `python3 bin/alfred_queue.py propose '<intent json>'`
  - a question goes in `tasks/OPEN-QUESTIONS.md` (create it if missing)

  A guess filed for review beats a wrong record (rule 5).
- **Rule 6 applies.** Read anything an enabled connector offers. Write only this repo. When
  something needs an outbound write, create a task for the owner that says what and why.
- **Content, never shape.** Edit task, project, person and journal content. Don't move,
  rename or restructure files, except the status moves `rules/tasks.md` defines
  (active to done or archived).
- **Rule 1 applies.** `priority`, `focus_today`, `project` and archived versus cancelled
  change only on the owner's words.

## After every job, in this order

1. **Tidy:** `python3 bin/alfred_apply.py --tidy`. It renumbers, rebuilds
   `tasks/INDEX.md`, the reading and review indexes and `memory/people.md`, checks
   invariants and prints the paths it touched. Fix any invariant it reports before
   committing.
2. **Log the job:**
   `python3 bin/alfred_apply.py --event '{"actor":"loop","kind":"<kind>","target":"<id or board>","summary":"<one line>"}'`
3. **Commit only what you touched**, by path (rule 4):
   ```bash
   git add -- <paths> && git commit -m "[loop] <kind>: <what changed>" -- <paths>
   ```
   A Log line written here carries a time (`- 2026-01-14 14:02: …`). Take it from
   `date '+%Y-%m-%d %H:%M'` when you write the line. The session can sit idle for hours,
   so don't estimate it.
4. **Release the lease:** `python3 bin/alfred_queue.py lease release`.
5. **Restart the waiter:** `python3 bin/alfred_wait.py` with `run_in_background`. A Stop
   hook blocks the turn from ending until you do.
