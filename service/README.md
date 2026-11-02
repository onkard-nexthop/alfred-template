# The website

Alfred's web interface: home, the board, tasks, projects, people, the log and the review
queue, on port `25373`.

It reads the repo and cannot write it. A click becomes an **intent**: one JSON file in the
queue directory, outside the repo. The host apply-loop (`bin/alfred_apply.py`, no model)
turns intents into Markdown edits and commits. `ROADMAP.md` says why that indirection is
the design.

## Run it

The boot hook (`bin/alfred_boot.sh`) starts it whenever you start `claude` in the repo and
Docker is available. To run it by hand:

```bash
docker compose -f service/compose.yaml up -d --build
docker compose -f service/compose.yaml logs -f     # what it's serving
docker compose -f service/compose.yaml down        # stop it
```

Then open <http://127.0.0.1:25373>. The `/service` slash command wraps these.

`service/.env` holds the per-host settings. `bin/alfred service start` writes it when it
is missing, and it is gitignored, since the uid belongs to this host.

- `ALFRED_UID` and `ALFRED_GID` are the host's uid and gid. Compose runs the container as
  that uid, so the queue directory is writable.
- `ALFRED_TZ` is the timezone.
- `ALFRED_BIND` defaults to `127.0.0.1` (this machine only). `ALFRED_PORT` defaults to
  `25373`. Keep it
  there. The site has no login, so any other bind exposes every task.
- `ALFRED_STATE_HOST` is the queue's absolute path. The compose default is
  `${XDG_STATE_HOME:-$HOME/.local/state}/alfred`, so the repo can live anywhere. Set it to
  use another directory.

## Access

There is no login. The site has no auth of its own. Run it behind a reverse proxy that
does auth, such as the Retinue portal. Keep the bind on `127.0.0.1`. Any other bind
exposes everything.

## Pages

An app shell: a sidebar, a top bar with search and the sync status, and a task slide-over
that opens from any list.

| Route | Shows |
|---|---|
| `/` | Home: Today (overdue, make progress today, up next) beside Upcoming (deadlines in the next 14 days), and Review items when there are any |
| `/board` | Every active task, in the order `tasks/INDEX.md` uses. `?view=projects`, `timeline`, `reading` and `reviews` regroup it. Filters live in the URL |
| `/tasks/{id}` | One task: its fields, description and Log. `?task={id}` on any page opens it as a slide-over |
| `/log`, `/log/{date}` | What happened, by day: the activity report and the recorded changes |
| `/projects`, `/projects/{slug}` | Project cards, drag to reorder, and one project's page and open tasks |
| `/people`, `/people/{slug}` | One note per person, and the active tasks that name them |
| `/review` | Proposals waiting on a decision, and intents that could not apply |
| `/history` | Recent commits with a diffstat. Shown as the Commits tab of Log |

The Board tabs are List, Projects, Timeline, Reading and Reviews. Reading tasks
(`kind: reading`) and review tasks (`kind: review`) show only on their own tabs. The old
paths `/tasks` (the list), `/journal`, `/reports`, `/timeline` and `/reading` no longer
exist and answer 404.

## Keyboard

`⌘K` (or `Ctrl K`) opens the command palette. `?` shows the full sheet.

| Key | Does |
|---|---|
| `n` | Quick add a task. Tokens: `#project`, `!1` priority, `^fri` deadline, `+today`, `+read`, `+review` |
| `t` | Tell Alfred |
| `/` | Filter the current list |
| `j` / `k`, `Enter` | Move the cursor, open the task |
| `x`, `d`, `f`, `s`, `m`, `e` | Select, mark done, toggle focus today, set the deadline, move to a project, edit fields |
| `g` then `h b r p e l v c` | Go to Home, Board, Reading, Projects, People, Log, Review, Commits |
| `a` / `r` on Review | Accept or reject the focused proposal |
| `⌘↵` | Send the open composer |

## Fragments and JSON for the page script

| Route | Returns |
|---|---|
| `/tasks/{id}/panel` | The task detail as the slide-over fragment |
| `/api/status` | The status pill and its panel, as HTML |
| `/api/sync` | Runner state as JSON, with pending and failed intent ids for the optimistic UI |
| `/api/asks`, `/api/asks/{id}` | Recent Tell Alfred prompts as HTML, and one prompt's state as JSON |
| `/api/index` | Titles for the command palette |
| `/api/changes?since=` | The "since you last looked" list |
| `/api/preview?ref=` | A hover card for a task, PR or Jira ref. PR and Jira titles come from the sweep's cache |
| `/healthz` | JSON: mount state, file counts, the last parse error |

## Writes

Each one queues an intent and answers at once.

| Route | Queues |
|---|---|
| `POST /api/tasks/{id}/field`, `/api/bulk` | `task.update`, one per task, with the `base` the page saw |
| `POST /api/tasks/{id}/describe` | `task.describe`, the text above `## Log` |
| `POST /api/tasks/new` | `task.create`, from quick add |
| `POST /tasks/{id}/note` | `task.note`. The loop reviews every note |
| `POST /rank`, `/projects/rank` | One `rank.set` or `project.rank` with the whole new order |
| `POST /projects/new`, `/projects/{slug}/note` | `project.create`, `project.note` |
| `POST /people/new`, `/people/{slug}/note` | `person.upsert` |
| `POST /review/{id}/accept`, `/review/{id}/reject` | The proposal as your own edit, or a note saying why not |
| `DELETE /pending/{id}` | Undo: drops an intent that has not been written yet |
| `POST /ask` | A Tell Alfred prompt, for the loop session. Not an intent |
| `POST /sync`, `/sweep` | Write queued edits now, or check every source now. Both answer 204 |

The JSON routes answer with the intent id, so the page can offer Undo while it waits. The
page marks an edit pending at once, then watches `/api/sync`. When the apply-loop commits,
the page refreshes in place. When the applier files an intent as failed, a toast says why
and links to Review.

The top bar's status dot says saved, saving N, Alfred offline, a source down or writes
paused. Its panel shows freshness per source, and the "Check now" button. One global
"synced 2h ago" would hide a source that has failed for days.

## Tell Alfred

Free text behind the "+" menu and `t`, for changes to the board. Questions stay in the
terminal. `POST /ask` drops the prompt into the queue's `asks/`. The waiter wakes the loop
session, which runs `routines/ask.md` and commits directly. Anything it had to guess waits
on Review. The page watches `/api/asks/{id}`, and a toast brings the reply. A prompt waits
while a full sweep is running, since both share one loop.

## Notes

A note added on a task lands in the task's Log within seconds. It then wakes the loop
session, which runs `routines/note-review.md`. A change the note states outright is
applied. An inferred one waits on Review.

## It cannot write

The repo is bind-mounted `:ro`, so the kernel enforces read-only. The container runs as
the host uid, with all capabilities dropped and a read-only root filesystem. It runs one
read-only `git log`, for `/history`.

## Rendering

Markdown renders per request and is cached on each file's mtime, so a commit shows on the
next page load. Tasks parse through `bin/alfred_rules.py`, the applier's own code, so the
board and `tasks/INDEX.md` agree on order. A file with broken frontmatter shows a parse
error on that one item. `/healthz` reports the most recent one.

## The rest of Alfred runs on the host

The website is the only container. Everything else starts with `claude` in the repo:

- The `SessionStart` hook starts this container and the host apply-loop
  (`bin/alfred_apply.py --loop`, detached). The apply-loop drains website clicks with no
  model, and outlives the session.
- The session runs as the `alfred` agent. Its first turn (`routines/boot.md`) schedules the
  sweep with `CronCreate` and starts `bin/alfred_wait.py`, which wakes the session for
  prompts, notes and "Check now".

```bash
python3 bin/alfred_queue.py status     # loop heartbeat, lease, queue, per-source freshness
python3 bin/alfred_apply.py --dry-run  # what the apply-loop would write now
python3 bin/track.py --digest FILE --summary   # what the sweep would close or create
```

Read `ROADMAP.md` before adding anything that writes.
