# Jira

**Enabled when** `connectors.jira.enabled` is true.
**Needs** the Atlassian `acli` CLI, authenticated. `connectors.jira.base_url` holds the
site URL. `project_keys` lists the keys whose references become links on the website.

Check with `acli jira auth status`. A failure means the connector is off for the session.
Say so once and carry on.

## What the code already does

`bin/collectors.py` runs the "my issues" query below with `acli`, with no model.
`bin/track.py` checks every task's `jira:` keys with `acli jira workitem view` and
reports Done and Backlog tickets, and open issues that no task tracks. The sweep acts on
both.

## The queries

The workflow and the queries are in `rules/tracking.md`: "my issues", stale issues, and
Backlog handling. For the Daily Activity Report, "recently moved" is:

```
assignee = currentUser() AND updated >= -1d
```

## Invocations

```bash
acli jira workitem search --jql '<JQL>' --paginate \
  --fields key,summary,status,priority,issuetype,assignee,reporter,labels
acli jira workitem view PROJ-123 --json        # full detail: description, comments
```

## Gotchas

- `--paginate` fetches every page. A fixed `--limit` silently truncates.
- `search --fields` rejects `updated` outright. `updated <= -7d` works fine as a JQL
  *filter* in the same query. `view` accepts `updated` without complaint.
- `search` cannot return comments. Comments take one `view` call per key.
- Issue references in replies always get a title plus link. See `rules/style.md`.

## If authentication breaks

Some organizations disable Basic Auth and personal API tokens entirely. They may also
require admin approval per OAuth app. There, neither a new API token nor a fresh
`acli jira auth login --web` works. An existing, already-authenticated session keeps
working, because it is no new consent grant.

So when `acli` starts failing in such an org, a regenerated token will not fix it. Say so
plainly. Treat the connector as off until the owner sorts out access.
