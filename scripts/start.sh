#!/usr/bin/env bash
# Start everything fitme needs on this machine, in dependency order:
#   1. ComfyUI   (native process, auto-detected — skipped if not found)
#   2. Edna      (remote MCP only — compose in ~/ai-space/Edna/avatar-ui;
#                 skipped when FITME_EDNA_MODE resolves in-process)
#   3. Ollama    (checked only; host install expected, --ollama starts the
#                 compose `llm` profile service instead)
#   4. fitme     (docker compose: monolith `fitme` by default, --split for
#                 the api+jobs+web profiles)
# Each component is health-checked before the script moves on. A failure in
# an optional component warns but does not stop the rest; a fitme failure
# makes the script exit non-zero.
#
# Usage:
#   scripts/start.sh [--split] [--ollama] [--build]
#                    [--skip-comfy] [--skip-edna] [--skip-fitme]
# Env overrides: COMFY_DIR, COMFY_PORT (8188), COMFY_EXTRA_ARGS, EDNA_DIR,
#                FITME_ROOT, FITME_EDNA_MODE, SUPABASE_DB_URL
set -uo pipefail

ROOT="${FITME_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
RUN_DIR="$ROOT/.run"; mkdir -p "$RUN_DIR"
COMFY_PORT="${COMFY_PORT:-8188}"
EDNA_DIR="${EDNA_DIR:-$HOME/ai-space/Edna}"
STATUS=0

BUILD=0; SPLIT=0; WITH_OLLAMA=0
SKIP_COMFY=0; SKIP_EDNA=0; SKIP_FITME=0
for a in "$@"; do case "$a" in
  --build) BUILD=1 ;;
  --split) SPLIT=1 ;;
  --ollama) WITH_OLLAMA=1 ;;
  --skip-comfy) SKIP_COMFY=1 ;;
  --skip-edna) SKIP_EDNA=1 ;;
  --skip-fitme) SKIP_FITME=1 ;;
  -h|--help) sed -n '2,19p' "${BASH_SOURCE[0]}"; exit 0 ;;
  *) echo "unknown option: $a (try --help)" >&2; exit 2 ;;
esac; done

log()  { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
have() { command -v "$1" >/dev/null 2>&1; }

# wait_http URL SECONDS REQUIRE_OK — poll until the URL answers (any HTTP
# response, or a 2xx when REQUIRE_OK=1), up to SECONDS.
wait_http() {
  local url="$1" end=$(( $(date +%s) + ${2:-60} )) ok="${3:-0}"
  while [ "$(date +%s)" -lt "$end" ]; do
    if [ "$ok" = 1 ]; then
      curl -fsS -m 3 -o /dev/null "$url" 2>/dev/null && return 0
    else
      curl -s  -m 3 -o /dev/null "$url" 2>/dev/null && return 0
    fi
    sleep 2
  done
  return 1
}

find_comfy() {
  local d
  for d in "${COMFY_DIR:-}" "$HOME/ai-space/ComfyUI" "$HOME/ai-space/comfyui" \
           "$HOME/ComfyUI" "$ROOT/../ComfyUI"; do
    [ -n "$d" ] && [ -f "$d/main.py" ] && { echo "$d"; return 0; }
  done
  return 1
}

start_comfy() {
  log "ComfyUI"
  [ "$SKIP_COMFY" = 1 ] && { echo "skipped (--skip-comfy)"; return 0; }
  local dir py=""
  dir="$(find_comfy)" || { echo "not found (set COMFY_DIR=/path/to/ComfyUI) — skipped"; return 0; }
  if curl -fsS -m 3 -o /dev/null "http://127.0.0.1:$COMFY_PORT/system_stats" 2>/dev/null; then
    echo "already running on :$COMFY_PORT"; return 0
  fi
  local c
  for c in "$dir/venv/bin/python" "$dir/.venv/bin/python"; do
    [ -x "$c" ] && { py="$c"; break; }
  done
  [ -n "$py" ] || py="$(command -v python3 || true)"
  [ -n "$py" ] || { warn "no python found for ComfyUI in $dir"; return 1; }
  echo "starting in $dir with $py (log: $RUN_DIR/comfyui.log)"
  # Word-splitting COMFY_EXTRA_ARGS is intentional (extra CLI flags).
  ( cd "$dir" && nohup "$py" main.py --listen 0.0.0.0 --port "$COMFY_PORT" \
      ${COMFY_EXTRA_ARGS:-} >"$RUN_DIR/comfyui.log" 2>&1 & echo $! > "$RUN_DIR/comfyui.pid" )
  if wait_http "http://127.0.0.1:$COMFY_PORT/system_stats" 90 1; then
    echo "ComfyUI up: http://localhost:$COMFY_PORT"
  else
    warn "ComfyUI did not answer within 90s — see $RUN_DIR/comfyui.log"; return 1
  fi
}

start_edna() {
  log "Edna"
  [ "$SKIP_EDNA" = 1 ] && { echo "skipped (--skip-edna)"; return 0; }
  # Unified backend (docs/architecture/unified-architecture.md): Edna's brain runs inside
  # fitme when FITME_EDNA_MODE=inprocess, or auto with SUPABASE_DB_URL set —
  # no remote MCP service to start. (The avatar voice UI still lives in the
  # Edna deployment; start it separately if you want the talking avatar.)
  local mode="${FITME_EDNA_MODE:-auto}"
  if [ "$mode" = "inprocess" ] \
     || { [ "$mode" = "auto" ] && [ -n "${SUPABASE_DB_URL:-}" ]; }; then
    echo "Edna unified in-process (FITME_EDNA_MODE=$mode) — no remote MCP service needed"
    return 0
  fi
  local dir="$EDNA_DIR/avatar-ui"
  [ -f "$dir/docker-compose.yml" ] || { echo "not found at $dir — skipped"; return 0; }
  have docker || { warn "docker not found"; return 1; }
  ( cd "$dir" && docker compose up -d ) || { warn "Edna compose up failed"; return 1; }
  if wait_http "http://127.0.0.1:8766/mcp" 120 0; then
    echo "Edna MCP up on :8766 (UI http://localhost:8090)"
  else
    warn "Edna MCP did not answer on :8766 within 120s — check: cd $dir && docker compose ps/logs"
    return 1
  fi
}

check_ollama() {
  log "Ollama"
  if curl -fsS -m 3 -o /dev/null "http://127.0.0.1:11434/api/tags" 2>/dev/null; then
    echo "host Ollama answering on :11434"; return 0
  fi
  if [ "$WITH_OLLAMA" = 1 ]; then
    ( cd "$ROOT" && docker compose --profile llm up -d ollama ) \
      && { echo "compose Ollama (llm profile) started on :11434"; return 0; } \
      || { warn "compose Ollama failed to start"; return 1; }
  fi
  echo "not responding on :11434 — advisor will use Edna, else Rules (--ollama starts the compose service)"
}

start_fitme() {
  log "fitme"
  [ "$SKIP_FITME" = 1 ] && { echo "skipped (--skip-fitme)"; return 0; }
  have docker || { warn "docker not found"; return 1; }
  cd "$ROOT" || return 1
  local svc="fitme"
  if [ "$SPLIT" = 1 ]; then
    echo "split topology: api + jobs + web profiles"
    local -a sargs=(--profile api --profile jobs --profile web up -d)
    [ "$BUILD" = 1 ] && sargs+=(--build)
    docker compose "${sargs[@]}" || return 1
    svc="fitme-web"
  else
    local -a args=(up -d)
    [ "$BUILD" = 1 ] && args+=(--build)
    docker compose "${args[@]}" fitme || return 1
  fi
  local hp
  hp="$(docker compose port "$svc" 8080 2>/dev/null | head -n 1 | sed 's/.*://')"
  [ -n "$hp" ] || hp=8080
  if wait_http "http://127.0.0.1:$hp/api/health" 120 1; then
    echo "fitme up: http://localhost:$hp/avatar/"
  else
    warn "fitme did not answer /api/health on :$hp within 120s — check: docker compose logs $svc"
    return 1
  fi
}

start_comfy  || warn "ComfyUI step failed (continuing)"
start_edna   || warn "Edna step failed (continuing — fitme falls back to Ollama/Rules)"
check_ollama || warn "Ollama step failed (continuing)"
start_fitme  || STATUS=1

echo
if [ "$STATUS" = 0 ]; then
  if [ "$SKIP_FITME" = 0 ]; then
    local_hp="$(docker compose -f "$ROOT/docker-compose.yml" port fitme 8080 2>/dev/null | head -n 1 | sed 's/.*://')"
    echo "Done. fitme: http://localhost:${local_hp:-8080}/avatar/"
  else
    echo "Done (fitme skipped)."
  fi
else
  echo "Done with errors — see WARNINGs above."
fi
exit $STATUS
