# Note review

The waiter's line is `{"kind":"note-review","job":N,"routine":"routines/note-review.md"}`.
The applier already wrote each owner note into its task's Log. This job checks whether a note
implies a change that has not been made.

## Run it

- Start line: `Note review (job N)`. `description`: `note-review`.
- Launch one `alfred-note-reviewer`. Prompt: `Review the waiting notes.`

## When it ends

- Say nothing unless the result names changed tasks. Then say them in one line.
- Finish with `finish-job` as `routines/loop.md` says. Use
  `--message "[loop] notes: <the result's task titles>"`. With nothing changed the command
  commits nothing and still releases the job.
