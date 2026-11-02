---
id: order-seeds
kind: task                      # task | reading | review
project: garden-planning     # matches a projects/<slug>.md and config.yaml's projects: map
status: active                  # active | done | archived | cancelled
priority: 3                     # the owner's ranking, 1 = highest; blank = unranked
project_order: null             # the owner's order within this project's section
deprioritized: false            # true lists it last, clearly labeled
focus_today: '2026-01-14'       # "make progress today" flag; self-expiring, see rules/tasks.md
deadline: 2026-01-20            # or null
created: '2026-01-01'
updated: '2026-01-14'           # last-touched date
updated_at: '2026-01-14T09:12:40-08:00'  # full timestamp; on files a run touched
completed: null                 # set when status -> done
jira: PROJ-123                  # optional issue key; a YAML list for several
pr: your-org/your-repo#123      # optional repo + PR number
review_requested: false         # true when this tracks a PR someone asked the owner to review
tags: [garden, seeds]
source: owner-request           # provenance: owner-request, pr-sweep, jira-sweep, ...
---

Order the spring seeds before the shop sells out.

The first line of the body is the task's human-readable title. Replies use that title.
They never use the `id` slug. See `rules/style.md`. Alfred keeps this description in step
with the Log.

## Log
- 2026-01-14 09:12: sweep: [your-repo#123](https://github.com/your-org/your-repo/pull/123) opened for the submodule bump
- 2026-01-14: flagged focus_today. Root cause looks like a stale submodule pin.
- 2026-01-01: created from the owner's request
