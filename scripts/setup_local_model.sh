#!/usr/bin/env bash
# Bring up the local vision-language model that reads garment briefs.
#
#   scripts/setup_local_model.sh            # install + pull + smoke test
#   scripts/setup_local_model.sh --check    # smoke test only, changes nothing
#   scripts/setup_local_model.sh --model qwen2.5vl:7b
#
# Nothing here needs a cloud account. If the machine cannot host a model, the
# script says so and the studio keeps working with the offline brief parser.
set -euo pipefail

MODEL="${FITME_OLLAMA_MODEL:-qwen2.5vl:3b}"
MODE="setup"

while [ $# -gt 0 ]; do
  case "$1" in
    --check) MODE="check" ;;
    --model) MODEL="$2"; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

say() { printf '  %-14s %s\n' "$1" "$2"; }
have() { command -v "$1" >/dev/null 2>&1; }

echo "fitme · local VLM bring-up"
echo

# ---------------------------------------------------------------- hardware
ram_gb=0
if [ -r /proc/meminfo ]; then
  ram_gb=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
fi
gpu="none"
if have nvidia-smi && nvidia-smi -L >/dev/null 2>&1; then
  gpu=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1)
fi
say "cpu" "$(uname -m), $(nproc) threads"
say "ram" "${ram_gb} GB"
say "gpu" "${gpu}"
say "model" "${MODEL}"
echo

if [ "$ram_gb" -lt 8 ] && [ "$gpu" = "none" ]; then
  say "warning" "under 8 GB RAM and no GPU: the offline parser will be used instead"
fi

# ---------------------------------------------------------------- install
if ! have ollama; then
  if [ "$MODE" = "check" ]; then
    say "ollama" "not installed"
    exit 1
  fi
  say "install" "ollama (https://ollama.com/install.sh)"
  if ! curl -fsSL https://ollama.com/install.sh | sh; then
    echo
    say "failed" "could not install ollama - staying on the offline parser"
    say "manual" "https://github.com/ollama/ollama/blob/main/docs/linux.md"
    exit 1
  fi
fi
say "ollama" "$(ollama --version 2>&1 | head -1)"

# the daemon is usually started by systemd; start one ourselves if it is not up
if ! curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  say "daemon" "starting 'ollama serve' in the background"
  nohup ollama serve >/tmp/fitme-ollama.log 2>&1 &
  for _ in $(seq 1 30); do
    curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
    sleep 1
  done
fi

if [ "$MODE" = "setup" ]; then
  say "pull" "${MODEL} (a few GB, one time)"
  ollama pull "${MODEL}"
fi

# ---------------------------------------------------------------- smoke test
say "smoke" "asking the model for one spec"
reply=$(python3 - "$MODEL" <<'PY'
import json, sys, urllib.request

model = sys.argv[1]
body = json.dumps({
    "model": model,
    "stream": False,
    "messages": [{"role": "user", "content":
        'Reply with JSON only: {"category": "skirt", "sleeve": "none", "length": "midi"}'}],
    "format": "json",
    "options": {"temperature": 0},
}).encode()
req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=body,
                            headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=180) as res:
        out = json.loads(res.read().decode())
    print(out["message"]["content"][:120].replace("\n", " "))
except Exception as exc:  # noqa: BLE001
    print(f"ERROR {exc}")
    sys.exit(1)
PY
) || reply="ERROR"
say "reply" "${reply}"

echo
if [ "${reply:0:5}" = "ERROR" ]; then
  say "result" "model did not answer; the offline parser still serves every brief"
  exit 1
fi

echo "Ready. Point the app at it:"
echo
echo "    export FITME_VLM_BACKEND=ollama"
echo "    export FITME_OLLAMA_MODEL=${MODEL}"
echo "    fitme vlm                     # confirm it is reachable"
echo "    fitme serve                   # studio: type a brief, press 'Read brief'"
echo "    fitme brief \"a relaxed crew neck tee in cotton jersey\" --out out/tee --draft"
echo
echo "Keep it on localhost: the gateway talks to 127.0.0.1:11434 and nothing else."
