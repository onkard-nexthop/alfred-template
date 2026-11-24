#!/usr/bin/env bash
# Manage this agent's website container and apply-loop. The /service command runs this.
#
#   bin/alfred service status
#   bin/alfred service start                    web container + apply-loop. Builds the image. Writes service/.env (host values) if missing
#   bin/alfred service stop                     apply-loop + web container
#   bin/alfred service restart [web|applier]    no argument: both. Restart never rebuilds. The waiter is never touched
#   bin/alfred service rebuild                  rebuild the image, recreate the container, check health
#   bin/alfred service logs
#   bin/alfred service url                      the site's local address
#   bin/alfred service start-applier|stop-applier   used by the boot and shutdown hooks
#
# Everything here is scoped to this repo's compose project (`alfred`) and to apply-loop
# processes that run this repo's script. ALFRED_NO_DOCKER=1 skips the container.
# This file is the same in Alfred, Herald and Warden except the block marked agent-specific.

cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd -P)

# --- agent-specific -----------------------------------------------------------------------
AGENT=alfred; UP=ALFRED; SVC=alfred; DEFAULT_PORT=25373
CFG_SECTION=""     # config.yaml section whose `port:` seeds a new service/.env ("" for none)
STATE_KEY=STATE_HOST     # the service/.env key that holds the state dir
STATE="${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}"
# Compose mounts STATE_HOST. Keep it equal to the state dir this script uses when the root is overridden.
[ -n "${ALFRED_STATE_ROOT:-}" ] && export STATE_HOST="${STATE_HOST:-$ALFRED_STATE_ROOT}"
APPLY_LOG="$STATE/runs/apply-loop.log"
BOOT_LOG="$STATE/runs/boot.log"
APPLIER_MATCH="alfred.cli apply --loop"
# `apply --detach` starts the loop in its own session. The loop holds an fcntl lock, so a second launch exits at once.
launch_applier() { uv run --quiet --frozen --project service --group host python -m alfred.cli apply --detach >>"$APPLY_LOG" 2>&1 </dev/null; }
# --- shared -------------------------------------------------------------------------------

no_docker_var="${UP}_NO_DOCKER"
WEB=1
if [ -n "${!no_docker_var:-}" ]; then WEB=0; WEB_NOTE="website: skipped (${UP}_NO_DOCKER)"
elif ! command -v docker >/dev/null 2>&1; then WEB=0; WEB_NOTE="website: docker not found"; fi

need_web() { [ "$WEB" = 1 ] && return 0; echo "$WEB_NOTE"; return 1; }

# The port, in precedence: the environment, the file, config.yaml's seed, the default.
cfg() { [ -n "$CFG_SECTION" ] && sed -n "/^$CFG_SECTION:/,/^[a-z]/p" config.yaml 2>/dev/null \
          | sed -nE "s/^[[:space:]]+$1:[[:space:]]*\"?([^\"#[:space:]]+).*/\1/p" | head -1; }

port() {
  local v="${UP}_PORT" p
  p="${!v:-}"
  [ -z "$p" ] && p=$(grep -E "^PORT=" service/agent.env 2>/dev/null | cut -d= -f2)
  [ -z "$p" ] && p=$(cfg port)
  echo "${p:-$DEFAULT_PORT}"
}

# Health is checked over 127.0.0.1. The site binds there only.
health() {
  local p; p=$(port)
  for _ in $(seq 1 "${1:-20}"); do
    curl -sf "http://127.0.0.1:$p/healthz" >/dev/null && { echo "website: healthy on 127.0.0.1:$p"; return 0; }
    sleep 1
  done
  echo "website: not healthy on 127.0.0.1:$p"; return 1
}

# Compose reads service/agent.env (committed: NAME, PORT) and service/.env (host: UID_, GID_, TZ,
# STATE_HOST) with --env-file. The names are common, so the call unsets them in the shell first:
# the shell would win over the files. PORT is passed
# from port() so that ${UP}_PORT still overrides the file. STATE_HOST keeps the shell value
# when the state root is overridden (set above).
compose() {
  local extra=()
  [ -f service/compose.agent.yaml ] && extra=(-f service/compose.agent.yaml)
  env -u NAME -u UID_ -u GID_ -u TZ PORT="$(port)" \
    docker compose --env-file service/agent.env --env-file service/.env -f service/compose.yaml ${extra[@]+"${extra[@]}"} "$@"
}

# The one writer of service/.env, the host values. agent.env is committed. The bind is always
# 127.0.0.1: the site has no login of its own. A .env without UID_ (the old format) is rewritten.
ensure_env() {
  grep -q '^UID_=' service/.env 2>/dev/null && return 0
  local tz; tz=$(cfg_tz)
  [ -z "$tz" ] && tz=$(readlink /etc/localtime 2>/dev/null | sed 's#.*/zoneinfo/##')
  cat > service/.env <<ENV
UID_=$(id -u)
GID_=$(id -g)
TZ=${tz:-UTC}
${STATE_KEY}=$STATE
ENV
  echo "wrote service/.env"
}
cfg_tz() { sed -nE 's/^[[:space:]]+timezone:[[:space:]]*"?([A-Za-z_]+\/[A-Za-z_\/+-]+).*/\1/p' config.yaml 2>/dev/null | head -1; }

# Docker Desktop does not start with macOS. Launch it and wait for the daemon.
ensure_docker() {
  docker info >/dev/null 2>&1 && return 0
  if [ "$(uname)" = Darwin ]; then echo "starting Docker Desktop..."; open -ga Docker || true; fi
  for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && return 0; sleep 2; done
  echo "website: Docker daemon is not reachable"; return 1
}

web_prep() { need_web && ensure_env && ensure_docker; }

# The applier names itself in $STATE/applier.lock (its pid, written after it takes the lock). The
# pid counts only while it runs and its command line holds $APPLIER_MATCH, so a reused pid is
# ignored. No machine-wide search: another agent's or a test copy's applier is never touched.
applier_pids() {
  local pid
  pid=$(head -n 1 "$STATE/applier.lock" 2>/dev/null | tr -dc '0-9')
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || return 0
  case "$(ps -o command= -p "$pid" 2>/dev/null)" in *"$APPLIER_MATCH"*) echo "$pid " ;; esac
}

# Stop this state dir's applier. SIGTERM makes it finish its tick and its in-flight operations
# (a git command killed mid-write leaves a stale index.lock), so wait up to 20 s for it to exit,
# then SIGKILL what is left.
stop_applier() {
  local PIDS alive p; PIDS=$(applier_pids)
  if [ -z "${PIDS// /}" ]; then echo "apply-loop: not running"; return 0; fi
  kill $PIDS 2>/dev/null || true
  for _ in $(seq 1 40); do
    alive=
    for p in $PIDS; do kill -0 "$p" 2>/dev/null && alive=1; done
    [ -z "$alive" ] && break
    sleep 0.5
  done
  if [ -n "$alive" ]; then kill -9 $PIDS 2>/dev/null || true; echo "apply-loop: killed (pids $PIDS)"
  else echo "apply-loop: stopped (pids $PIDS)"; fi
}

# The loop holds a lock for its lifetime; a second start exits at once.
start_applier() {
  launch_applier && echo "apply-loop: started or already running" \
    || { echo "apply-loop: failed to start"; return 1; }
}

# One lock around start, stop, restart and rebuild, so a SessionEnd and a SessionStart cannot
# interleave. A lock older than 120 s is stale. The lock dir is removed when the script exits.
# `<agent> shutdown` takes the same lock itself, checks `$STATE/start-pending`, then runs
# `service stop` with SERVICE_LOCK_HELD=1, so this script does not wait for its own caller.
# `<agent> boot` writes `$STATE/start-pending` (its pid) before it runs `service start`, which takes
# the lock, runs `up -d` and checks /healthz. Boot removes the file afterwards.
LOCK="$STATE/.service.lock"
lock_age() { local m; m=$(stat -c %Y "$LOCK" 2>/dev/null || stat -f %m "$LOCK" 2>/dev/null) || return 1; echo $(( $(date +%s) - m )); }
take_lock() {
  [ -n "${SERVICE_LOCK_HELD:-}" ] && return 0
  mkdir -p "$STATE" || return 1
  local age
  for _ in $(seq 1 130); do
    mkdir "$LOCK" 2>/dev/null && { trap 'rmdir "$LOCK" 2>/dev/null' EXIT; return 0; }
    age=$(lock_age) || continue
    if [ "$age" -gt 120 ]; then rmdir "$LOCK" 2>/dev/null; continue; fi
    sleep 1
  done
  echo "service: another start/stop is running (lock $LOCK)"; return 1
}

container_state() { docker inspect -f '{{.State.Status}}' "$AGENT-service" 2>/dev/null || echo missing; }

# `up -d`, then make sure the container runs. If not, recreate it once and log its state on failure.
up_web() {
  compose up -d "$@" $SVC || echo "website: compose failed"
  [ "$(container_state)" = running ] && return 0
  echo "website: container is $(container_state), recreating once"
  compose up -d --force-recreate $SVC || true
  sleep 2
  [ "$(container_state)" = running ] && return 0
  echo "website: container did not start. docker inspect state:"
  docker inspect -f '{{json .State}}' "$AGENT-service" 2>&1
  return 1
}

case "${1:-status}" in
  status)
    if need_web; then compose ps; fi
    echo "apply-loop pids: $(applier_pids)"
    [ "$WEB" = 1 ] && health 1 ;;
  start)
    take_lock || exit 1
    w=0; web_prep && w=1
    rc=0
    [ "$w" = 1 ] && { up_web --build || rc=1; }
    start_applier || rc=1
    [ "$w" = 1 ] && { health || rc=1; }
    exit $rc ;;
  stop)
    take_lock || exit 1
    stop_applier
    if need_web; then compose stop && echo "website: stopped" || echo "website: compose stop failed"; fi ;;
  restart)
    take_lock || exit 1
    case "${2:-all}" in
      web)     web_prep && compose restart $SVC && health ;;
      applier) stop_applier; start_applier ;;
      all)     rc=0; if web_prep; then compose restart $SVC && health || rc=1; fi
               stop_applier; start_applier || rc=1; exit $rc ;;
      *) echo "usage: restart [web|applier]"; exit 2 ;;
    esac ;;
  rebuild) take_lock || exit 1
           web_prep && { compose down; up_web --build --force-recreate && health; } ;;
  logs)    tail -n 20 "$APPLY_LOG" "$BOOT_LOG" 2>/dev/null; if need_web; then compose logs --tail 50; fi ;;
  url)     echo "http://127.0.0.1:$(port)" ;;
  start-applier) start_applier ;;
  stop-applier)  stop_applier ;;
  *) echo "usage: bin/alfred service status|start|stop|restart [web|applier]|rebuild|logs|url"; exit 2 ;;
esac
