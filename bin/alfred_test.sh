#!/usr/bin/env bash
# The one test entry point. Runs each check in order and stops at the first failure.
# ruff, pyright and pytest run in the uv env under service/. The web typecheck, vitest and the API-types check run in service/web.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/service"
# npm ci empties node_modules. Through a symlink that would empty the link's target.
if [ -L web/node_modules ]; then
  echo "alfred test: service/web/node_modules is a symlink. npm ci would empty its target. Remove the link and run npm ci in this checkout." >&2
  exit 1
fi
command -v uv >/dev/null || { echo "alfred test: uv is required (https://docs.astral.sh/uv/)" >&2; exit 1; }
command -v npm >/dev/null || { echo "alfred test: npm is required" >&2; exit 1; }

step() { printf '\n== %s\n' "$1"; }

step "ruff check"
uv run --frozen ruff check ../alfred app ../tests
step "pyright"
uv run --frozen --group host pyright -p pyproject.toml
step "pytest (tests/)"
(cd "$ROOT" && uv run --frozen --project service --group host --group dev python -m pytest -q --rootdir "$ROOT" -c service/pyproject.toml)
step "npm run typecheck"
cd web
if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then npm ci --no-audit --no-fund; fi
npm run --silent typecheck
step "npm test (vitest)"
npm test --silent
step "API types staleness (web/src/api/schema.ts)"
npm run --silent check:api || { echo "schema.ts is stale: run 'npm run gen:api' in service/web and commit it" >&2; exit 1; }
echo "all checks passed"
