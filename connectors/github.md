# GitHub

**Enabled when** `connectors.github.enabled` is true.
**Needs** the `gh` CLI, authenticated. `connectors.github.login` holds the owner's
handle. `org` is the organization most PRs live in. `repos` lists repo names whose
`repo#123` references become links on the website.

Check with `gh auth status`. A failure means the connector is off for the session. Say so
once and carry on.

## What the code already does

`bin/collectors.py` collects the owner's open PRs (the three searches below) and the
events feed, with no model. It first probes `gh api /orgs/<org>/repos` when `org` is set.
An org that enforces SAML SSO makes an unauthorized token's searches return an empty
list, with no error. The probe turns that silence into a recorded failure.

`bin/track.py` checks every task's `pr:` with `gh pr view` and reports merged and closed
PRs, and open PRs that no task tracks. The sweep acts on both outputs.

## My PRs

GitHub's search has no OR between qualifiers. So "my PRs" takes three separate calls,
merged and deduped by repo and number.

```bash
gh search prs --author=@me           --state=open --json repository,number,title,url
gh search prs --assignee=@me         --state=open --json repository,number,title,url
gh search prs --review-requested=@me --state=open --json repository,number,title,url
```

## One PR in detail

```bash
gh pr view your-org/your-repo#123 --json title,body,state,reviews,comments
```

`reviews` answers "is this still blocked on me". Look for an `APPROVED` entry from
`connectors.github.login`. When it is there, the tracking task is done. See
`rules/tracking.md`.

## Activity feed

For the Daily Activity Report:

```bash
gh api /users/<login>/events --paginate
```

Authenticated as the owner, this includes private-org activity. Filter client-side to
the day's window.

## Gotchas

- `--paginate` fetches every page. A fixed `--limit` silently truncates, which looks like
  "nothing else is open".
- `gh search prs` caps results. For an exhaustive sweep across a busy account, page
  explicitly.
- PR references in replies always get a link. See `rules/style.md`.
