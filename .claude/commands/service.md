---
description: Start, stop, or check the website and the apply-loop
argument-hint: "[status|start|stop|restart [web|applier]|rebuild|logs|url|sync|sweep|loop|loop-logs]"
---

Manage the website with `$ARGUMENTS` (default: `status`). Report the result in at most three lines.

| Argument | Run |
|---|---|
| `status` | `bin/alfred service status` (compose `ps`, apply-loop pids, `/healthz`) |
| `start` | `bin/alfred service start`: write the env file if missing, build the image, start the web container and the apply-loop, then verify health. Then start the waiter (`bin/alfred wait`, `run_in_background`) if this session has none |
| `stop` | `bin/alfred service stop`: the apply-loop, then `compose stop` on the web container (the container stays). `bin/alfred shutdown` also ends the waiter and the ownership claim |
| `restart` | `bin/alfred service restart`: the web container and the apply-loop. It never rebuilds. The waiter is not touched |
| `restart web` | `bin/alfred service restart web`: only the web container, then verify health |
| `restart applier` | `bin/alfred service restart applier`: only the apply-loop |
| `rebuild` | `bin/alfred service rebuild`: `compose down`, rebuild the image, recreate the web container, then check `/healthz` |
| `logs` | `bin/alfred service logs`: the tail of the apply-loop and boot logs, then the container's |
| `url` | `bin/alfred service url`: the site's local address |
| `sync` | `bin/alfred status` to see the queued count. The applier drains edits within seconds |
| `sweep` | `bin/alfred sweep-now`, the full sweep as a background subagent job |
| `loop` | `bin/alfred status` for the loop heartbeat, per-source freshness and queue depth |
| `loop-logs` | `tail -50 ~/.local/state/alfred/runs/apply-loop.log ~/.local/state/alfred/runs/boot.log` |

The script names `-f service/compose.yaml`, whose project is `alfred`, and stops only
apply-loop processes that run this repo's script. That keeps every action to this agent. Never run `docker stop`,
`docker rm`, `docker compose down` without `-f` (only `rebuild` uses `down`), or a prune. Other agents' containers run on this host.

For the port, the env files and the bind address see `service/README.md`.

Health-check over `127.0.0.1`.

If Docker is unavailable, say so in one line and stop. Don't run the service any other way.
`ALFRED_NO_DOCKER=1` skips the container. On macOS the script starts Docker Desktop itself.
