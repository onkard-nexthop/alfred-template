#!/usr/bin/env bash
# SessionStart hook: bring up everything Alfred needs that isn't the model.
#
# Runs on every `claude` started in this repo (the "startup" matcher in
# .claude/settings.json), async, so it never delays the prompt. Every step is
# a no-op when already running, which is what makes typing `claude` the whole
# start procedure. The model's own half (cron, waiter) is routines/boot.md.
#
#   `bin/alfred boot` does the work: it claims ownership when nobody owns, recovers any
#   job a dead session had claimed, starts the applier, then runs `bin/alfred service start`
#   (writes service/.env if missing, builds the image, `up -d`, checks /healthz). A second
#   session claims nothing, but it runs `service start` too. While that runs,
#   `<state>/start-pending` names boot's pid, so a SessionEnd that overlaps this start stops
#   nothing and hands ownership to this session.
#
# The waiter is the session's own background command. routines/boot.md starts it, because
# only a command the session started can wake it.
#
# ALFRED_NO_DOCKER=1 skips the container. Use it in a throwaway clone: its compose file
# names the same container as the live site, and `up -d` would replace the real one.
# The same hook shape runs in Herald and Warden.

cd "$(dirname "$0")/.." || exit 0
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
STATE="${ALFRED_STATE_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/alfred}"
mkdir -p "$STATE/runs"
exec >>"$STATE/runs/boot.log" 2>&1
echo "--- $(date '+%Y-%m-%dT%H:%M:%S%z') session start"

# config.yaml is personal and untracked. Seed it from the tracked example on first run.
[ -f config.yaml ] || { [ -f config.example.yaml ] && cp config.example.yaml config.yaml \
  && echo "seeded config.yaml from config.example.yaml"; }

bin/alfred boot || echo "boot: failed"
exit 0
