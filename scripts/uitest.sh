#!/usr/bin/env bash
# Drive the console in jsdom. With BASE set it tests that studio; without it,
# it starts one on a spare port with the mock engine and a throwaway job dir.
#
#   scripts/uitest.sh                      # self-contained, no GPU needed
#   BASE=http://localhost:8033/ scripts/uitest.sh
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
ui="$here/tests/ui"

command -v node >/dev/null 2>&1 || { echo "uitest skipped: node is not installed"; exit 0; }
if [ ! -d "$ui/node_modules" ]; then
  echo "installing jsdom (one time, ~10 MB)"
  (cd "$ui" && npm install --silent --no-fund --no-audit)
fi

if [ -n "${BASE:-}" ]; then
  BASE="$BASE" node "$ui/studio.js"
  exit $?
fi

cd "$here/backend"        # uvicorn imports app.main from the backend root

port="${PORT:-8099}"
var_dir="$(mktemp -d)"
log="$(mktemp)"
FITME_ENGINE=mock FITME_VAR="$var_dir" \
  python3 -m uvicorn app.main:app --host 127.0.0.1 --port "$port" >"$log" 2>&1 &
pid=$!
cleanup() { kill "$pid" >/dev/null 2>&1 || true; rm -rf "$var_dir" "$log"; }
trap cleanup EXIT

for _ in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:$port/api/healthz" >/dev/null 2>&1; then break; fi
  sleep 0.25
done

BASE="http://127.0.0.1:$port/" node "$ui/studio.js"
