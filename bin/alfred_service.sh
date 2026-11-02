#!/usr/bin/env bash
# Manage this agent's website container and apply-loop. The /service command runs this.
#
#   bin/alfred service status
#   bin/alfred service start                    web container + apply-loop. Builds the image. Writes service/.env if missing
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
COMPOSE=(docker compose -f service/compose.yaml)

# --- agent-specific -----------------------------------------------------------------------
AGENT=alfred; UP=ALFRED; SVC=alfred; DEFAULT_PORT=25373
CFG_SECTION=""     # config.yaml section whose `port:` seeds a new service/.env ("" for none)
STATE_KEY=ALFRED_STATE_HOST     # the service/.env key that holds the state dir
STATE="${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}"
# Compose mounts ALFRED_STATE_HOST. Keep it equal to the state dir this script uses when the root is overridden.
[ -n "${ALFRED_STATE_ROOT:-}" ] && export ALFRED_STATE_HOST="${ALFRED_STATE_HOST:-$ALFRED_STATE_ROOT}"
APPLY_LOG="$STATE/runs/apply-loop.log"
BOOT_LOG="$STATE/runs/boot.log"
APPLIER_MATCH="$ROOT/bin/alfred_apply.py --loop"
# flock holds the lock for the loop's lifetime. It forks, so two processes match APPLIER_MATCH.
launch_applier() {
  mkdir -p "$STATE/runs"
  setsid nohup flock -n "$STATE/.apply-loop.lock" \
    python3 "$ROOT/bin/alfred_apply.py" --loop </dev/null >>"$APPLY_LOG" 2>&1 &
}
# --- shared -------------------------------------------------------------------------------

no_docker_var="${UP}_NO_DOCKER"
WEB=1
if [ -n "${!no_docker_var:-}" ]; then WEB=0; WEB_NOTE="website: skipped (${UP}_NO_DOCKER)"
elif ! command -v docker >/dev/null 2>&1; then WEB=0; WEB_NOTE="website: docker not found"; fi

need_web() { [ "$WEB" = 1 ] && return 0; echo "$WEB_NOTE"; return 1; }

# service/.env, in precedence: the environment, the file, config.yaml's seed, the default.
cfg() { [ -n "$CFG_SECTION" ] && sed -n "/^$CFG_SECTION:/,/^[a-z]/p" config.yaml 2>/dev/null \
          | sed -nE "s/^[[:space:]]+$1:[[:space:]]*\"?([^\"#[:space:]]+).*/\1/p" | head -1; }

port() {
  local v="${UP}_PORT" p
  p="${!v:-}"
  [ -z "$p" ] && p=$(grep -E "^${UP}_PORT=" service/.env 2>/dev/null | cut -d= -f2)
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

# The one writer of service/.env. The bind is always 127.0.0.1: the site has no login of its own.
ensure_env() {
  [ -f service/.env ] && return 0
  local tz; tz=$(cfg_tz)
  [ -z "$tz" ] && tz=$(readlink /etc/localtime 2>/dev/null | sed 's#.*/zoneinfo/##')
  cat > service/.env <<ENV
${UP}_UID=$(id -u)
${UP}_GID=$(id -g)
${UP}_TZ=${tz:-UTC}
${STATE_KEY}=$STATE
${UP}_BIND=127.0.0.1
${UP}_PORT=$(port)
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

applier_pids() { pgrep -f "$APPLIER_MATCH" | tr '\n' ' ' || true; }

# Stop every matching process of this repo, wait up to 5 s for a clean exit, then SIGKILL what is left.
stop_applier() {
  local PIDS alive p; PIDS=$(applier_pids)
  if [ -z "${PIDS// /}" ]; then echo "apply-loop: not running"; return 0; fi
  kill $PIDS 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do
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

case "${1:-status}" in
  status)
    if need_web; then "${COMPOSE[@]}" ps; fi
    echo "apply-loop pids: $(applier_pids)"
    [ "$WEB" = 1 ] && health 1 ;;
  start)
    w=0; web_prep && w=1
    [ "$w" = 1 ] && { "${COMPOSE[@]}" up -d --build $SVC || echo "website: compose failed"; }
    start_applier; rc=$?
    [ "$w" = 1 ] && { health || rc=1; }
    exit $rc ;;
  stop)
    stop_applier
    if need_web; then "${COMPOSE[@]}" down && echo "website: stopped" || echo "website: compose down failed"; fi ;;
  restart)
    case "${2:-all}" in
      web)     web_prep && "${COMPOSE[@]}" restart $SVC && health ;;
      applier) stop_applier; start_applier ;;
      all)     rc=0; if web_prep; then "${COMPOSE[@]}" restart $SVC && health || rc=1; fi
               stop_applier; start_applier || rc=1; exit $rc ;;
      *) echo "usage: restart [web|applier]"; exit 2 ;;
    esac ;;
  rebuild) web_prep && "${COMPOSE[@]}" up -d --build --force-recreate $SVC && health ;;
  logs)    tail -n 20 "$APPLY_LOG" "$BOOT_LOG" 2>/dev/null; if need_web; then "${COMPOSE[@]}" logs --tail 50; fi ;;
  url)     echo "http://127.0.0.1:$(port)" ;;
  start-applier) start_applier ;;
  stop-applier)  stop_applier ;;
  *) echo "usage: bin/alfred service status|start|stop|restart [web|applier]|rebuild|logs|url"; exit 2 ;;
esac
