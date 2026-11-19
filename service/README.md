# The website

Alfred's web interface: the board, tasks, projects, people, the log and the review
queue, on port `25373`.

It reads the repo and cannot write it. A click becomes an **intent**: one JSON file in
the queue directory, outside the repo. The host apply-loop (`bin/alfred_apply.py`, no
model) turns intents into Markdown edits and commits. "The rule" below says why that
indirection is the design.

## Run it

```bash
docker compose -f service/compose.yaml up -d --build
docker compose -f service/compose.yaml logs -f     # what it's serving
docker compose -f service/compose.yaml down        # stop it
```

Then open <http://127.0.0.1:25373>. The `/service` slash command wraps these. The boot
hook (`bin/alfred_boot.sh`) starts the container with every session.

`service/agent.env` is committed: `NAME` and `PORT`, the same in every clone. `bin/alfred
service start` writes `service/.env` when it is missing, with the host's uid and gid
(`UID_`, `GID_`), the timezone (`TZ`) and the state path (`STATE_HOST`). Compose reads
both with two `--env-file` flags and runs the container as that uid, so the state
directory is writable. `service/.env` is gitignored, since those values belong to this host.

`PORT` (in `agent.env`) defaults to `25373`. The compose file binds `127.0.0.1` only (this
machine). The site has no login, so any other bind exposes every task and journal entry.

## Rolling back the UI

The pre-revamp site is the Docker image tagged `alfred-service:checkpoint-2`. To go back,
run `docker tag alfred-service:checkpoint-2 alfred-service:local`, then
`docker compose -f service/compose.yaml up -d alfred` with no `--build`. The revamp
itself is tag `ui-revamp` (`48ceda4`).

## Access

There is no login. The site has no auth of its own. Run it behind a reverse proxy that
does auth, such as the Retinue portal. Keep the bind on `127.0.0.1`. Any other bind
exposes everything.

## Pages

An app shell: a sidebar, a top bar with search and the sync status, and a task
slide-over that opens from any list. `?` lists the keyboard shortcuts.

| Route | Shows |
|---|---|
| `/` | Home: Today (overdue, make progress today, up next) beside Upcoming (deadlines in the next 14 days), and Review items when there are any |
| `/board` | Every active task, in the order `tasks/INDEX.md` uses. `?view=projects`, `timeline` and `reading` regroup it. Filters live in the URL |
| `/tasks/{id}` | One task: its fields, description and Log. `?task={id}` on any page opens it as a slide-over |
| `/log`, `/log/{date}` | What happened, by day: the activity report, the journal entry and the recorded changes |
| `/projects`, `/projects/{slug}` | Project cards, drag to reorder, and one project's page and open tasks |
| `/people`, `/people/{slug}` | One note per person, and the active tasks that name them |
| `/review` | Proposals waiting on a decision, and intents that could not apply |
| `/history` | Recent commits with a diffstat. Shown as the Commits tab of Log |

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
| `POST /review/{id}/accept`, `/review/{id}/reject` | The proposal as the owner's own edit, or a note saying why not |
| `DELETE /pending/{id}` | Undo: drops an intent that has not been written yet |
| `POST /ask` | A Tell Alfred prompt, for the loop session. Not an intent |
| `POST /sync`, `/sweep` | Write queued edits now, or check every source now. Both answer 204 |

The JSON routes answer with the intent id, so the page can offer Undo while it waits.
The page marks an edit pending at once, then watches `/api/sync`. When the apply-loop
commits, the page refreshes in place. When the applier files an intent as failed, a
toast says why and links to Review.

The top bar's status dot says saved, saving N, Alfred offline, a source down or writes
paused. Its panel shows freshness per source. One global "synced 2h ago" would hide a
source that has failed for days.

## Tell Alfred

Free text behind the "+" menu and `t`, for changes to the board. Questions stay in the
terminal. `POST /ask` drops the prompt into the queue's `asks/`. The waiter wakes the
loop session, which hands it to an `alfred-asker` subagent (`routines/loop.md`). The
subagent edits the repo and the session commits. Anything it had to
guess waits on Review. The page watches `/api/asks/{id}`, and a toast brings the reply.

## It cannot write

The repo is bind-mounted `:ro`, so the kernel enforces read-only. The container runs as
the host uid, with all capabilities dropped and a read-only root filesystem. It runs one
read-only `git log`, for `/history`.

## Rendering

Markdown renders per request and is cached on each file's mtime, so a commit shows on
the next page load. Tasks parse through `bin/alfred_rules.py`, the applier's own code,
so the board and `tasks/INDEX.md` agree on order. A file with broken frontmatter shows a
parse error on that one item. `/healthz` reports the most recent one.

## The rule

Read this before changing what the website can do or adding anything that writes.

The website writes only intents, and only to the queue. It never writes the repo. The
applier (`bin/alfred_apply.py`) turns each intent into a Markdown edit and a commit. The
Alfred loop session is the other writer, and the two take turns through a lease.

### What that guarantees

- **The repo is mounted `:ro`.** The kernel enforces it, so a bug here cannot touch
  the data. `docker compose exec alfred touch /data/x` must fail. Re-test it after any
  change to the container.
- **No file is written by two processes at once.** The website writes no task file.
  The applier holds a lock, waits on the loop's lease, and refuses a dirty working tree.
- **Git is read-only here.** `/history` runs `git log`. Only the applier and the loop
  commit.
- **The board and `tasks/INDEX.md` agree.** Both order tasks with `bin/alfred_rules.py`,
  and the applier regenerates the index in the same run that changes a task.
- **No login of its own.** Access control lives in a reverse proxy such as the Retinue
  portal. The bind stays on `127.0.0.1`.

### Not done yet

1. **Dismissing a failed intent from Review.** It stays listed until the queue prunes it.
2. **Editing a project page's body.** Notes append. The page itself is edited in a
   terminal.

### Still not planned

- Rendering anything from outside the repo.
- The website running `git` in a way that writes, or shelling out to the applier.
- The website talking to external systems. Connectors belong to the Alfred session on
  the host, which has the credentials.
