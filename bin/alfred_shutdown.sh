#!/usr/bin/env bash
# SessionEnd hook: stop the website and the apply-loop when the session that
# owns the loop ends. A plain second session leaves them running, and so does
# any session that ends while another session owns the loop. The same hook shape
# runs in Herald and Warden.
#
# "Owns" means loop.json's owner_pid is this hook's ancestor (the claude
# process that is ending) or is no longer alive.

cd "$(dirname "$0")/.." || exit 0
STATE="${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}"
mkdir -p "$STATE/runs"
exec >>"$STATE/runs/boot.log" 2>&1
echo "--- $(date '+%Y-%m-%dT%H:%M:%S%z') session end"

OWNER=$(python3 bin/alfred_queue.py loop 2>/dev/null \
  | python3 -c 'import json,sys; print(json.load(sys.stdin).get("owner_pid") or "")' 2>/dev/null)

if [ -n "$OWNER" ] && kill -0 "$OWNER" 2>/dev/null \
   && tr '\0' ' ' <"/proc/$OWNER/cmdline" 2>/dev/null | grep -q claude; then
  # Owner is alive. Is it this session (an ancestor of this hook)?
  p=$$
  mine=
  while [ -n "$p" ] && [ "$p" -gt 1 ]; do
    [ "$p" = "$OWNER" ] && mine=1 && break
    p=$(awk '/^PPid:/{print $2}' "/proc/$p/status" 2>/dev/null)
  done
  if [ -z "$mine" ]; then
    echo "shutdown: skipped, another session owns the loop (pid $OWNER)"
    exit 0
  fi
fi

# Release a lease this session still holds, so the next boot starts clean.
python3 bin/alfred_queue.py lease release >/dev/null 2>&1 || true

# Stop the apply-loop and the website. The service script honours ALFRED_NO_DOCKER.
bin/alfred service stop
exit 0
