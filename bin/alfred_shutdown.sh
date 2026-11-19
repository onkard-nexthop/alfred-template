#!/usr/bin/env bash
# SessionEnd hook: when this session owns Alfred, `bin/alfred shutdown` stops the waiter and
# the applier, then the web container (compose stop). It takes the service lock first and
# stops nothing when a boot's `<state>/start-pending` named a live pid before or during its
# wait. A plain second session leaves everything alone. `bin/alfred service stop` honours
# ALFRED_NO_DOCKER. The same hook shape runs in Herald and Warden.

cd "$(dirname "$0")/.." || exit 0
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
STATE="${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}"
mkdir -p "$STATE/runs"
exec >>"$STATE/runs/boot.log" 2>&1
echo "--- $(date '+%Y-%m-%dT%H:%M:%S%z') session end"

bin/alfred shutdown
exit 0
