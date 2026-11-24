# Daily Activity Report

One consolidated report per day of the owner's work across five sources: Claude Code sessions,
Slack, GitHub, Jira and email. It is the narrative record of what happened, for the owner to
read and for the performance-review story. The task-sync rules in `rules/tracking.md` keep the
board current. This report is a separate deliverable.

## When it runs

The `alfred-reporter` subagent drafts it after each sweep (`routines/loop.md`). The sweep has
already synced tasks and written `journal/events/YYYY-MM.jsonl`. Build the narrative from the event log
plus a top-up query for what the sweep does not cover. Don't re-sweep all five sources.
`bin/alfred status` shows which sources were healthy. Name a source that
failed every sweep as a gap in the report. Skip a source whose
`connectors.<name>.enabled` in `config.yaml` is false (`claude`, `slack`, `github`, `jira`,
`email`), and don't name it. The owner can also ask for a report directly.

For the sweep, draft yesterday's report if neither a draft nor an approved copy exists.
Draft any other missing recent day the same way.

## The five sources

1. **Claude Code sessions.** Run `bin/alfred collect --day YYYY-MM-DD` for the
   report's date. It writes `journal/activity/YYYY-MM-DD.json` (about 15 KB): per session
   the prompts, narration, tools and PR links, plus the owner's own commits in each repo the sessions
   touched, and the owner's GitHub events. Read that file. The sweep job's commit includes it.
2. **Slack.** `mcp__claude_ai_Slack__slack_search_public_and_private`, `from:me` and
   `to:me`, for the day.
3. **GitHub.** The events in the digest, plus the open-PR searches in
   `rules/tracking.md` for what is open now. `gh api /users/<login>/events` adds anything
   else, where `<login>` is `connectors.github.login`.
4. **Jira.** `acli jira workitem search` with `assignee = currentUser() AND updated >= -1d`,
   next to the "My Jira issues" query in `rules/tracking.md`.
5. **Email.** `mcp__claude_ai_Gmail__search_threads` for the day. Skip GitHub and Jira
   notifications.

**The day's `## Log`.** The owner adds notes to a day on the website. They land in
`## Log` in `journal/YYYY/MM/<date>.md`, newest first. Read that file for the report's date
before you draft, and again before you approve a draft. Treat each note as the owner's word.
Work what it states into the report, and let the text above `## Log` keep up, the way a
task's description follows its Log. Never edit or remove a Log line.

Cross-reference every finding against `tasks/active/**`. Lead with what is new or changed.
Don't restate the board. Before you change a task, read `rules/tasks.md` and `rules/tracking.md`.

## Draft and approval

1. Write the report to `journal/reports/drafts/YYYY-MM-DD.md`. That directory is
   gitignored, because a draft is not approved yet. The website shows drafts at
   `/log/<date>`.
2. In a loop job, stop there. Don't ask the owner anything (`routines/loop.md`).
3. **Approved by the owner's word.** In an interactive session, if the owner asks for changes or says it
   looks good, apply the changes, then move the file to `journal/reports/YYYY-MM-DD.md`
   with `**Status:** approved YYYY-MM-DD` right after the title. Delete the draft and commit
   by path.
4. **Approved by the next sweep.** The sweep approves any draft dated before today:
   move it the same way. Look in `journal/events/*.jsonl` for a `task.describe` event whose
   `target` is the draft's date and that has a `body` field. With none, write
   `**Status:** auto-approved YYYY-MM-DD (no changes requested)`. With one, the owner edited the
   draft on the website. Write `**Status:** auto-approved YYYY-MM-DD (edited by the owner YYYY-MM-DD)`,
   with the date of the latest such event. The draft file already holds the owner's text.
   Mention it in one line the next time you reply to the owner.

## Report format

Organize by project. Group items under the project they belong to (the
display names in `config.yaml`'s `projects:`), with an `## Other` section for the rest
(hiring, social Slack, admin email). Tag each bullet with its source:
`(Slack)`, `(GitHub)`, `(Jira)`, `(Claude)` or `(email)`. Put full links in `## References`.

```
# Daily Activity Report — YYYY-MM-DD

**Status:** draft

## <Project display name>
- bullet (Source)

## Other
- bullet (Source)

## Tasks created / updated / closed today

## Open questions

## References
- Slack: [thread links]
- GitHub: [PR and issue links]
- Jira: [ticket links]
- Email: [links worth keeping]
```

Skip any section with nothing to report. The report is plain Markdown with no frontmatter.
Keep the `**Status:**` line on its own line right after the title. The website reads it for
the banner at the top of `/log/<date>`.
