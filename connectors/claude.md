# Claude Code transcripts

**Enabled when** `connectors.claude.enabled` is true. It defaults to on, because the
transcripts are local files.
**Needs** nothing beyond Claude Code. Transcripts live under `~/.claude/projects/` (or
`$ALFRED_TRANSCRIPTS`).

## What reads them

- **The sweep.** `bin/collectors.py --source claude` summarizes recent sessions with no
  model: prompts, PR links and the repos touched. `--since <hours>` sets the window.
- **"Tell Alfred" prompts.** When a prompt points at recent work ("see the
  transcripts"), `python3 bin/collectors.py --source claude --since 48` is the quick
  read.
- **The Daily Activity Report.** `bin/collectors.py --day YYYY-MM-DD` reconstructs
  the day and writes `journal/activity/YYYY-MM-DD.json`: prompts, narration, tools, PR
  links and the owner's commits.

## Gotchas

- Transcripts hold everything typed into every session on this machine, for every repo.
  Summarize what bears on the owner's tasks. Never copy secrets or unrelated content into
  the repo.
