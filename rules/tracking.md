# Tracking Jira and GitHub

Every non-Backlog, non-Done Jira issue and every open PR of the owner's has exactly one active
task. The `alfred-sweeper` agent keeps that true once a day, using `bin/track.py` for the
matching. Run the same rules by hand when the owner asks to check Jira or PRs.

- **A failed source is not a quiet source.** Its watermark does not advance, so the next
  run retries the window. Act on nothing from a failed source. Don't widen a window because
  one looks empty.
- **Only a verified artifact closes a task.** A merged PR in the task's `pr:` or a Done
  ticket in its `jira:` closes it. Anything read from prose goes to `/review`, such as a
  Slack thread that sounds finished.
- **A Backlog ticket goes to `/review`.** Whether the task ends archived or done is the
  owner's call.

## The queries

**My Jira issues.** Assigned to the owner, or reported by the owner and unassigned. Not done and not in
Backlog.

```
(assignee = currentUser() OR (reporter = currentUser() AND assignee is EMPTY))
AND statusCategory != Done AND status != Backlog
```

Order by `priority DESC, updated DESC`. Narrow with `AND project = "X"`, `AND status = "Y"`
or `AND text ~ "Z"`. The JQL clause is enough for Backlog. Don't run a second
`status = Backlog` query. The owner ignores Backlog unless the owner asks for it.

**Stale issues.** Append this to the clause above and order by `priority DESC, updated ASC`:

```
AND (priority = P0 OR (priority = P1 AND updated <= -1d)
     OR (priority = P2 AND updated <= -7d) OR (priority = P3 AND updated <= -30d)
     OR (priority = P4 AND updated <= -90d))
```

**My PRs.** Two `gh search prs` calls with `--author=@me` and `--assignee=@me`, each with `--state=open --json repository,number,title,url`.
Merge the results and dedupe by repo and number. GitHub search has no OR between
qualifiers.

## PRs

Give every open PR, or tight group of PRs, one active task. A tight group is the same
change ported across repos or branches, or PRs that share a ticket. When a PR merges or
closes, the sweep closes its task.

- **Project.** Pick it from the content and the slugs in `config.yaml`'s `projects:`.
- **Review requests.** GitHub review requests are not tracked here. Do not poll for them or create tasks
  for them. The review list (`kind: review`, `tasks/active/reviews/`) holds docs (Google Docs and other
  documents waiting on the owner's review). It also holds a PR review when it was asked for outside
  GitHub (Slack, email, a meeting) and the owner is not a requested reviewer on that PR. If the owner
  later becomes a requested reviewer on such a PR, retire the task.

## Jira issues

Run the "My Jira issues" query without the stale filter. Then:

- Give each issue with no task one. Check `jira:` in active and done tasks. A done task
  can track an open ticket when the work is finished and the ticket is not.
- Tightly related tickets, such as one release's checklist items, share one task.
- One task can carry both `jira:` and `pr:` when they are one piece of work.
- Put the Jira title, status and priority in the task's `## Log`.
- Project. Infer it from the content.

## Reading Jira and GitHub

- **Jira:** `acli`, already signed in as the owner. Read only.
  ```bash
  acli jira workitem search --jql '<JQL>' --paginate \
    --fields key,summary,status,priority,issuetype,assignee,reporter,labels
  acli jira workitem view PROJ-123 --json
  ```
  `--paginate` fetches every page, and a fixed `--limit` truncates. `search --fields`
  rejects `updated`, but `updated <= -7d` works as a JQL filter. `view` accepts `updated`.
- **GitHub:** `gh`, signed in as `connectors.github.login`. `gh pr view <ref> --json
  title,body,state,reviews,comments`.
- **Slack:** search needs a go-ahead. A prompt from the owner asking for the owner's Slack activity is it.
  Glean (`search`, `read_document`, `chat`, `employee_search`, `code_search`) searches
  company docs and finds people.
- **One task's history:** `git log --follow tasks/active/<id>.md`. Add
  `--invert-grep --grep='^\[auto\]' --grep='^\[loop\]'` to see only the owner's own commits.
