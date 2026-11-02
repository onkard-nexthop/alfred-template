# Ask

Runs when the owner types into the "Tell Alfred" box on the website. The waiter wakes the
loop session with `{"kind": "ask", "ids": [...]}`.

## What you're given

```bash
python3 bin/alfred_queue.py asks      # every waiting prompt: ask_id, text, ts
```

The text is the owner speaking to you. The site is reachable only from this machine, so the sender is the
owner.

## What to do

The box is for changes to the board: tasks, projects, people, notes. If a prompt is a pure
question, say in the reply that questions go in the terminal session, and answer in one
line if you can.

For each prompt, oldest first:

1. **Work out what the owner wants.** Use everything you can read: task files, every
   enabled connector, and the Claude transcripts under `~/.claude/projects/` (or
   `python3 bin/collectors.py --source claude --since 48`). "Project X has some PRs out,
   see the transcripts" means read them.
2. **Do it.** Edit the files directly, following `rules/tasks.md`: one-line frontmatter
   edits, `updated:`, a timed Log line and status moves. If the owner asks for a sweep, run
   `routines/sweep.md` after the edits. You already hold the lease.
3. **When you're unsure, don't guess.** That covers two tasks it could mean, a date with
   two readings, archived versus cancelled, and a project that doesn't exist. File each
   such edit to `/review` with `python3 bin/alfred_queue.py propose '<intent json>'` and say
   so in the reply.
4. **Reply.**
   ```bash
   python3 bin/alfred_queue.py finish-ask <ask_id> --reply "<1–3 sentences>" --applied <n> --held <n>
   ```
   Name tasks by title. Say what changed, what went to `/review`, and anything you
   couldn't do and why. The text shows under the prompt on the homepage.

Then run the after-job steps in `routines/loop.md`. The commit message is
`[loop] ask: <short summary of the prompt>`.

A prompt is the owner's own words. So unlike a sweep or a note review, it may set
`priority`, `focus_today`, `project` and archived versus cancelled, when its words say so.

Rules 1 and 6 apply. Create a task for any outbound write.
