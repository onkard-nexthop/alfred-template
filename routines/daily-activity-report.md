# Daily Activity Report

One consolidated report per day of the owner's work across Claude Code sessions and every
enabled connector: GitHub, Jira, Slack and email. It is the narrative record of what
happened, for the owner to read and for their work record. The task-sync rules in
`rules/tracking.md` keep the board current. This report is a separate deliverable.

## When it runs

The sweep drafts it (step 5 of `routines/sweep.md`). The sweep has already synced tasks and
written `journal/events/YYYY-MM.jsonl`. Build the narrative from the event log plus a
top-up query for what the sweep does not cover. Don't re-sweep every source.
`python3 bin/alfred_queue.py status` shows which sources were healthy. Name a source that
failed every sweep as a gap in the report. Skip a source whose
`connectors.<name>.enabled` in `config.yaml` is false (`claude`, `slack`, `github`, `jira`,
`email`), and don't name it. A report from one source is still a useful report. The owner
can also ask for a report directly.

For the sweep, draft yesterday's report if neither a draft nor an approved copy exists.
Draft any other missing recent day the same way.

## The sources

1. **Claude Code sessions** (`claude`). Run `python3 bin/collectors.py --day YYYY-MM-DD`
   for the report's date. It writes `journal/activity/YYYY-MM-DD.json`: per session the
   prompts, narration, tools and PR links, plus the owner's own commits in each repo the
   sessions touched, and their GitHub events. Read that file. The sweep's commit includes
   it. See `connectors/claude.md`.
2. **Slack** (`slack`). `from:me` and `to:me`, for the day. See `connectors/slack.md`.
3. **GitHub** (`github`). The events in the digest, plus the open-PR searches in
   `rules/tracking.md` for what is open now. See `connectors/github.md`.
4. **Jira** (`jira`). `assignee = currentUser() AND updated >= -1d`, next to the "My Jira
   issues" query in `rules/tracking.md`. See `connectors/jira.md`.
5. **Email** (`email`). The day's mail. Skip GitHub and Jira notifications. See
   `connectors/email.md`.

Cross-reference every finding against `tasks/active/**`. Lead with what is new or changed.
Don't restate the board. Task changes follow `rules/tasks.md` and `rules/tracking.md`.

## Draft and approval

1. Write the report to `journal/reports/drafts/YYYY-MM-DD.md`. Create the directory if
   needed. It is gitignored, because a draft is not approved yet. The website shows drafts
   at `/log/<date>`.
2. In a loop job, stop there. Don't ask the owner anything (`routines/loop.md`).
3. **Approved by the owner's word.** In an interactive session, if the owner asks for
   changes or says it looks good, apply the changes, then move the file to
   `journal/reports/YYYY-MM-DD.md` with `**Status:** approved YYYY-MM-DD` right after the
   title. Delete the draft and commit by path.
4. **Approved by the next sweep.** The sweep approves any draft dated before today: move it
   the same way, with `**Status:** auto-approved YYYY-MM-DD (no changes requested)`.
   Mention it in one line the next time you reply to the owner.

## Report format

Organize by project. Group items under the project they belong to (the display names in
`config.yaml`'s `projects:`), with an `## Other` section for the rest. Tag each bullet with
its source: `(Slack)`, `(GitHub)`, `(Jira)`, `(Claude)` or `(email)`. Put full links in
`## References`.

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
