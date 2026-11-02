#!/usr/bin/env bash
# SessionStart hook: bring up everything Alfred needs that isn't the model.
#
# Runs on every `claude` started in this repo (the "startup" matcher in
# .claude/settings.json), async, so it never delays the prompt. Every step is
# a no-op when already running, which is what makes typing `claude` the whole
# start procedure. The model's own half (cron, waiter) is routines/boot.md.
#
#   `bin/alfred service start` does the work: it writes service/.env if missing, builds
#   the image, starts the website container and the apply-loop (one at a time, detached,
#   so edits keep landing while no session is open), and checks /healthz.
#
# ALFRED_NO_DOCKER=1 skips the container. Use it in a throwaway clone: its compose file
# names the same container as the live site, and `up -d` would replace the real one.
# The same hook shape runs in Herald and Warden.

cd "$(dirname "$0")/.." || exit 0
STATE="${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}"
mkdir -p "$STATE/runs"
exec >>"$STATE/runs/boot.log" 2>&1
echo "--- $(date '+%Y-%m-%dT%H:%M:%S%z') session start"

bin/alfred service start || echo "website: start failed"
exit 0
