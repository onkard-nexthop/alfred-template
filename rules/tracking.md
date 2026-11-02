# Tracking Jira and GitHub

Every non-Backlog, non-Done Jira issue and every open PR of the owner's has exactly one
active task. `routines/sweep.md` keeps that true on each sweep, using `bin/track.py` for
the matching. Run the same rules by hand when the owner asks to check Jira or PRs.

**Gated on connectors.** The PR rules run only when `connectors.github.enabled` is true.
The issue rules run only when `connectors.jira.enabled` is true. When one is off, skip
that half and record nothing for it. When both are off, this file is inert. Exact
invocations and gotchas live in `connectors/github.md` and `connectors/jira.md`.

- **A failed source is not a quiet source.** Its watermark does not advance, so the next
  run retries the window. Act on nothing from a failed source. Don't widen a window because
  one looks empty.
- **Only a verified artifact closes a task.** A merged PR in the task's `pr:` or a Done
  ticket in its `jira:` closes it. Anything read from prose goes to `/review`, such as a
  chat thread that sounds finished.
- **A Backlog ticket goes to `/review`.** Whether the task ends archived or done is the
  owner's call.

## The queries

**My Jira issues.** Assigned to the owner, or reported by them and unassigned. Not done and
not in Backlog.

```
(assignee = currentUser() OR (reporter = currentUser() AND assignee is EMPTY))
AND statusCategory != Done AND status != Backlog
```

Order by `priority DESC, updated DESC`. Narrow with `AND project = "X"`, `AND status = "Y"`
or `AND text ~ "Z"`. The JQL clause is enough for Backlog. Don't run a second
`status = Backlog` query. Backlog stays out of every view unless the owner asks.

**Stale issues.** Append this to the clause above and order by `priority DESC, updated ASC`.
Adjust the priority names and tolerances to the owner's own scheme.

```
AND (priority = P0 OR (priority = P1 AND updated <= -1d)
     OR (priority = P2 AND updated <= -7d) OR (priority = P3 AND updated <= -30d)
     OR (priority = P4 AND updated <= -90d))
```

**My PRs.** Three `gh search prs` calls with `--author=@me`, `--assignee=@me` and
`--review-requested=@me`, each with `--state=open --json repository,number,title,url`.
Merge the results and dedupe by repo and number. GitHub search has no OR between
qualifiers.

## PRs

Give every open PR, or tight group of PRs, one active task. A tight group is the same
change ported across repos or branches, or PRs that share a ticket. When a PR merges or
closes, the sweep closes its task.

- **Project.** Pick it from `config.yaml`'s `projects:` map, from the PR's repo and title.
  When nothing fits, create a project (see `rules/tasks.md`).
- **Review requests count.** Track them, with `review_requested: true` and `kind: review`.
  Create the file in `tasks/active/reviews/`. A tight group of review PRs shares one task.
  Track all of them. Don't invent a filter for what counts as frivolous. When the owner
  names a PR, author, repo or bot to stop tracking, add it to this section as an
  exception.
- **Check the review status.** Before listing a review request as pending, run
  `gh pr view <ref> --json reviews`. If `connectors.github.login` has an APPROVED entry,
  or the PR is closed, skip it or close its task.

## Jira issues

Run the "My Jira issues" query without the stale filter. Then:

- Give each issue with no task one. Check `jira:` in active and done tasks. A done task
  can track an open ticket when the work is finished and the ticket is not.
- Tightly related tickets, such as one release's checklist items, share one task. Write
  several keys as a YAML list in `jira:`.
- One task can carry both `jira:` and `pr:` when they are one piece of work.
- Put the Jira title, status and priority in the task's `## Log`.
- Project. Infer it from the ticket's project key and content, using `config.yaml`'s
  `projects:` map.
