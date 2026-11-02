---
description: Start, stop, or check the website, the apply-loop and the Alfred loop
argument-hint: "[status|start|stop|restart [web|applier]|rebuild|logs|url|sync|sweep|loop|loop-logs]"
---

Manage the website with `$ARGUMENTS` (default: `status`). Report the result in at most three lines.

| Argument | Run |
|---|---|
| `status` | `bin/alfred service status` (compose `ps`, apply-loop pids, `/healthz`) |
| `start` | `bin/alfred service start`: write `service/.env` if missing, build the image, start the web container and the apply-loop, then verify health |
| `stop` | `bin/alfred service stop`: the apply-loop and the web container |
| `restart` | `bin/alfred service restart`: the web container and the apply-loop. It never rebuilds. The waiter is not touched |
| `restart web` | `bin/alfred service restart web`: only the web container, then verify health |
| `restart applier` | `bin/alfred service restart applier`: only the apply-loop |
| `rebuild` | `bin/alfred service rebuild`: rebuild the image, recreate the web container, then check `/healthz` |
| `logs` | `bin/alfred service logs`: the tail of the apply-loop and boot logs, then the container's |
| `url` | `bin/alfred service url`: the site's local address |
| `sync` | `python3 bin/alfred_apply.py` to drain queued edits now |
| `sweep` | `/alfred-sweep`, the full sweep in this session |
| `loop` | `python3 bin/alfred_queue.py status` for the loop heartbeat, per-source freshness and queue depth |
| `loop-logs` | `tail -50 ~/.local/state/alfred/runs/apply-loop.log ~/.local/state/alfred/runs/boot.log` |

The script names `-f service/compose.yaml`, whose project is `alfred`, and stops only
apply-loop processes that run this repo's script. That keeps every action to this agent. Never run `docker stop`,
`docker rm`, `docker compose down` without `-f`, or a prune. Other agents' containers run on this host.

`service/.env` is the one place for the website's per-host settings: `ALFRED_UID`, `ALFRED_GID`,
`ALFRED_TZ`, `ALFRED_STATE_HOST`, `ALFRED_BIND` and `ALFRED_PORT` (default `25373`). The script writes it on
the first start. Nothing asks about the bind: it is `127.0.0.1`.

Health-check over `127.0.0.1`. The site has no login of its own, so keep `ALFRED_BIND` at `127.0.0.1`. Access goes
through an auth proxy such as the Retinue portal, over an SSH tunnel.

If Docker is unavailable, say so in one line and stop. Don't run the service any other way.
`ALFRED_NO_DOCKER=1` skips the container. On macOS the script starts Docker Desktop itself.
