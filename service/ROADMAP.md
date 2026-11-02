# Website roadmap

Read this before changing what the website can do.

## The rule

The website writes only intents, and only to the queue. It never writes the repo. The
applier (`bin/alfred_apply.py`) turns each intent into a Markdown edit and a commit. The
Alfred loop session is the other writer, and the two take turns through a lease.

## What that guarantees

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

## Not done yet

1. **Dismissing a failed intent from Review.** It stays listed until the queue prunes it.
2. **Editing a project page's body.** Notes append. The page itself is edited in a
   terminal.

## Still not planned

- Rendering anything from outside the repo.
- The website running `git` in a way that writes, or shelling out to the applier.
- The website talking to external systems. Connectors belong to the Alfred session on
  the host, which has the credentials.
