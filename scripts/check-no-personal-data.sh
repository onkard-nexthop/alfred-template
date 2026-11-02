#!/usr/bin/env bash
# Guard against personal or company-specific content reaching the template.
#
# This template was derived from one person's working repo. The scrub was manual, so
# this check is what keeps it scrubbed on every future commit.
#
#   ./scripts/check-no-personal-data.sh          # scan the tree
#   ./scripts/check-no-personal-data.sh --self-test
#
# Exits non-zero on any hit. Runs in CI and is worth wiring as a pre-commit hook.
# Needs GNU grep (for -P).
#
# This file is excluded from its own scan, since it necessarily contains the patterns
# it looks for.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 2

SELF="scripts/check-no-personal-data.sh"
STATUS=0

# Case-INSENSITIVE patterns (ERE). Identities and domains, where casing varies.
PATTERNS_I=(
  '/home/[a-z][a-z0-9_-]*/'      # absolute paths that exist on one machine only
  '/var/www/'
  '[a-z0-9.-]+\.(internal|corp|intranet)\.[a-z]{2,}'
  '\b[a-z0-9-]+\.k8s\.[a-z0-9.-]+'
)

# Case-SENSITIVE patterns (PCRE). Anything whose shape depends on casing — running
# these case-insensitively matches ordinary prose and makes the gate useless.
PATTERNS_P=(
  # A real Atlassian site. The placeholder subdomains are allowed below.
  '\b[a-z0-9-]+\.atlassian\.net'
  # Slack-shaped user IDs: U or W, 8-10 more chars, at least one digit. The digit
  # lookahead is what stops this matching words like WARRANTIES.
  '\b[UW](?=[A-Z0-9]{8,10}\b)(?=[A-Z0-9]*[0-9])[A-Z0-9]{8,10}\b'
)

# Paths that legitimately hold placeholder-looking content, plus CODEOWNERS, which
# has to name a real maintainer to do its job. A clone replaces or deletes it.
ALLOW_PATH='^(examples/|setup/templates/|\.github/CODEOWNERS)'

# Lines that are obviously placeholders rather than real values.
ALLOW_LINE='your-org|your-repo|example\.(com|org|net)|PROJ-123'

say() { printf '%s\n' "$*" >&2; }

# Set by --self-test: scan the filesystem instead of the git index, so a planted
# probe file (which is untracked by definition) is actually seen.
FORCE_FS_SCAN=0

file_list() {
  local files=""
  if [[ $FORCE_FS_SCAN -eq 0 ]] && git rev-parse --git-dir >/dev/null 2>&1; then
    files=$(git ls-files)
  fi
  # An unstaged working tree makes `git ls-files` empty, which would pass this
  # check without scanning anything. Fall back to the filesystem so the gate
  # can never succeed vacuously.
  if [[ -z "$files" ]]; then
    files=$(find . -type f -not -path './.git/*' | sed 's|^\./||')
  fi
  printf '%s\n' "$files" | grep -v -x -F "$SELF" || true
}

report() {
  local pattern="$1" hits="$2"
  if [[ -n "$hits" ]]; then
    say "FAIL  pattern: $pattern"
    printf '%s\n' "$hits" | sed 's/^/      /' >&2
    STATUS=1
  fi
}

scan() {
  local files pattern hits
  files=$(file_list)
  [[ -z "$files" ]] && { say "nothing to scan"; return; }

  for pattern in "${PATTERNS_I[@]}"; do
    hits=$(printf '%s\n' "$files" \
      | xargs -r grep -InEi -- "$pattern" 2>/dev/null \
      | grep -vE "$ALLOW_PATH" | grep -vE "$ALLOW_LINE" || true)
    report "$pattern" "$hits"
  done

  for pattern in "${PATTERNS_P[@]}"; do
    hits=$(printf '%s\n' "$files" \
      | xargs -r grep -InP -- "$pattern" 2>/dev/null \
      | grep -vE "$ALLOW_PATH" | grep -vE "$ALLOW_LINE" || true)
    report "$pattern" "$hits"
  done
}

check_no_live_data() {
  # The template ships empty collections. Real tasks, journal entries and
  # per-person notes mean someone committed their own data into the template.
  local stray
  stray=$(find tasks journal memory/people -name '*.md' -not -name 'INDEX.md' 2>/dev/null || true)
  if [[ -n "$stray" ]]; then
    say "FAIL  live data committed into the template:"
    printf '%s\n' "$stray" | sed 's/^/      /' >&2
    STATUS=1
  fi

  if [[ -f .claude/alfred-host-initialized ]]; then
    say "FAIL  .claude/alfred-host-initialized is present; it belongs only in a clone"
    STATUS=1
  fi
}

self_test() {
  # Prove the gate actually catches things, rather than passing because a pattern
  # silently stopped matching. One planted string per pattern family.
  local tmp="__denylist_self_test__.md" failed=0
  FORCE_FS_SCAN=1
  local probes=(
    'site https://realcorp.atlassian.net/browse/X'
    'slack id U08SA7SNA90'
    'see /home/someone/notes'
  )
  local probe
  for probe in "${probes[@]}"; do
    printf '%s\n' "$probe" > "$tmp"
    STATUS=0
    scan >/dev/null 2>&1
    if [[ $STATUS -eq 0 ]]; then
      say "SELF-TEST FAILED: not caught -> $probe"
      failed=1
    fi
    rm -f "$tmp"
  done
  [[ $failed -eq 0 ]] && say "self-test passed: every probe was caught"
  exit $failed
}

if [[ "${1:-}" == "--self-test" ]]; then
  self_test
fi

scan
check_no_live_data

if [[ $STATUS -eq 0 ]]; then
  say "clean: no personal or company-specific content found"
fi
exit $STATUS
