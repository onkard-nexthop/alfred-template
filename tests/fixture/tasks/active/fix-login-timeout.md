---
id: fix-login-timeout
kind: task
project: work
status: active
priority: 1
focus_today: '2026-01-15'
deadline: '2026-01-15'
created: '2026-01-05'
updated: '2026-01-15'
updated_at: '2026-01-15T09:30:00+00:00'
completed: null
jira: PROJ-130
pr: "example-org/app#42"
tags: [login, bug]
source: owner-request
---

Fix the login timeout that logs users out after five minutes.

The session cookie expires before the refresh token is used.
[app#42](https://github.com/example-org/app/pull/42) moves the refresh earlier.

**Learnings:** _(filled at EOD)_

## Log
- 2026-01-15 09:30: website: focus_today=2026-01-15
- 2026-01-05: created from the owner's request
