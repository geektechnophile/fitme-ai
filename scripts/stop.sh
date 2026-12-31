#!/usr/bin/env bash
# Stop everything scripts/start.sh started, in reverse order:
#   fitme -> Edna -> ComfyUI
# Default is `docker compose stop` (containers kept, volumes untouched).
# --down additionally removes containers/networks (`docker compose down`,
# volumes are STILL kept — data in fitme-data/ollama-data survives).
#
# Usage:
#   scripts/stop.sh [--down] [--skip-comfy] [--skip-edna] [--skip-fitme]
# Env overrides: COMFY_DIR, COMFY_PORT (8188), EDNA_DIR, FITME_ROOT
set -uo pipefail

ROOT="${FITME_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
RUN_DIR="$ROOT/.run"
COMFY_PORT="${COMFY_PORT:-8188}"
EDNA_DIR="${EDNA_DIR:-$HOME/ai-space/Edna}"
STATUS=0

DOWN=0; SKIP_COMFY=0; SKIP_EDNA=0; SKIP_FITME=0
PROFILES=(--profile api --profile jobs --profile web --profile body
          --profile video --profile worker --profile llm)
for a in "$@"; do case "$a" in
  --down) DOWN=1 ;;
  --skip-comfy) SKIP_COMFY=1 ;;
  --skip-edna) SKIP_EDNA=1 ;;
  --skip-fitme) SKIP_FITME=1 ;;
  -h|--help) sed -n '2,11p' "${BASH_SOURCE[0]}"; exit 0 ;;
  *) echo "unknown option: $a (try --help)" >&2; exit 2 ;;
esac; done

log()  { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
have() { command -v "$1" >/dev/null 2>&1; }

stop_fitme() {
  log "fitme"
  [ "$SKIP_FITME" = 1 ] && { echo "skipped (--skip-fitme)"; return 0; }
  have docker || { warn "docker not found"; return 1; }
  cd "$ROOT" || return 1
  if [ "$DOWN" = 1 ]; then
    docker compose "${PROFILES[@]}" down
  else
    docker compose "${PROFILES[@]}" stop
  fi
}

stop_edna() {
  log "Edna"
  [ "$SKIP_EDNA" = 1 ] && { echo "skipped (--skip-edna)"; return 0; }
  local dir="$EDNA_DIR/avatar-ui"
  [ -f "$dir/docker-compose.yml" ] || { echo "not found at $dir — skipped"; return 0; }
  have docker || { warn "docker not found"; return 1; }
  if [ "$DOWN" = 1 ]; then
    ( cd "$dir" && docker compose down )
  else
    ( cd "$dir" && docker compose stop )
  fi
}

stop_comfy() {
  log "ComfyUI"
  [ "$SKIP_COMFY" = 1 ] && { echo "skipped (--skip-comfy)"; return 0; }
  local pidfile="$RUN_DIR/comfyui.pid" pid i
  if [ -f "$pidfile" ]; then
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for i in $(seq 1 10); do
        kill -0 "$pid" 2>/dev/null || break; sleep 1
      done
      kill -0 "$pid" 2>/dev/null && { kill -9 "$pid" 2>/dev/null || true; }
      echo "stopped (pid $pid)"
    else
      echo "pidfile stale (comfy not running from start.sh)"
    fi
    rm -f "$pidfile"; return 0
  fi
  if curl -fsS -m 3 -o /dev/null "http://127.0.0.1:$COMFY_PORT/system_stats" 2>/dev/null; then
    if have fuser; then
      fuser -k "$COMFY_PORT/tcp" >/dev/null 2>&1 && echo "stopped via port $COMFY_PORT (no pidfile)"
    else
      warn "ComfyUI answers on :$COMFY_PORT but no pidfile and no fuser — stop it manually (ss -ltnp | grep $COMFY_PORT)"
      return 1
    fi
  else
    echo "not running"
  fi
}

stop_fitme || STATUS=1
stop_edna  || warn "Edna step failed (continuing)"
stop_comfy || warn "ComfyUI step failed (continuing)"

echo
[ "$STATUS" = 0 ] && echo "Done." || echo "Done with errors — see WARNINGs above."
exit $STATUS
