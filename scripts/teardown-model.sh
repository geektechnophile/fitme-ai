#!/usr/bin/env bash
# fitme studio · remove the model, and the setup built for it
#
# This undoes docs/GPU-DEPLOY.md steps 1-5: the garment-gen clone, its conda env,
# GarmentCode and the ~8.6 GB of weights. What it does NOT touch is this repo —
# the studio keeps working afterwards, on the mock engine, with the same console
# and the same 119 tests.
#
#   bash scripts/teardown-model.sh                  # dry run: what would go, how big
#   bash scripts/teardown-model.sh --yes            # actually delete it
#   bash scripts/teardown-model.sh --only weights,env --yes
#   bash scripts/teardown-model.sh --all            # also the clone, .env and the outputs
#   bash scripts/teardown-model.sh --skip hfcache --yes
#
# Phases, in the order they run:
#   weights     <root>/weights       patternmaker/model.safetensors, garmentsewer/dpt.pt
#   tokenizer   <root>/cache         the InternVL3-2B tokenizer/source
#   gccheckout  <root>/GarmentCode   the GarmentCode clone (stage 2 needs it)
#   env         conda env            conda env remove -n swifttailor
#   residue     stale site-packages links into a checkout that is about to be gone
#   hfcache     ~/.cache/huggingface/models--*InternVL*, ~/.cache/torch
#   jobs        backend/var/jobs     rendered patterns — NOT touched unless asked
#   envfile     backend/.env         SWIFTTAILOR_* lines, commented out — not default
#   checkout    <root>               the garment-gen clone itself — not default
#
# The dry run is the default on purpose: nothing is deleted until --yes, and the
# two phases that throw away work you cannot re-download in five minutes (rendered
# patterns, the clone) are opt-in.
#
# Exit codes: 0 done or nothing to do · 1 refused (bad path) · 2 bad arguments.

set -uo pipefail

# the header comment is the help text, verbatim — and nothing after it
usage() { awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
BACKEND="$REPO/backend"

CONFIRM=0
ONLY=""
SKIP=""
EXTRA_ALL=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes|-y)   CONFIRM=1 ;;
    --dry-run)  CONFIRM=0 ;;
    --all)      EXTRA_ALL=1 ;;
    --only=*)   ONLY="${1#--only=}" ;;
    --only)     shift; ONLY="${1:-}" ;;
    --skip=*)   SKIP="${1#--skip=}" ;;
    --skip)     shift; SKIP="${1:-}" ;;
    -h|--help)  usage; exit 0 ;;
    *)          echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done
ONLY="${ONLY//,/ }"
SKIP="${SKIP//,/ }"

# ---------------------------------------------------------------- colours
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  B=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GRN=$'\033[32m'
  YEL=$'\033[33m'; OFF=$'\033[0m'
else
  B=""; DIM=""; RED=""; GRN=""; YEL=""; OFF=""
fi

FREED_KB=0
DONE=()
LEFT=()

say()  { printf '%s\n' "$*"; }
warn() { printf '%s%s%s\n' "$YEL" "$*" "$OFF"; }
bad()  { printf '%s%s%s\n' "$RED" "$*" "$OFF"; }

# What runs by default is "the model and the environment built for it". The three
# phases that throw away something you cannot get back in five minutes -- the
# rendered patterns, the .env guesswork, the git clone -- only run when asked.
DEFAULT_PHASES="weights tokenizer gccheckout env residue hfcache"
ALL_PHASES="$DEFAULT_PHASES jobs envfile checkout"

in_list() {                          # in_list <name> "<space separated list>"
  local n="$1" list="$2" x
  for x in $list; do [ "$x" = "$n" ] && return 0; done
  return 1
}

want_phase() {                       # want_phase <name>
  local name="$1"
  if [ -n "$ONLY" ]; then in_list "$name" "$ONLY" && return 0 || return 1; fi
  if in_list "$name" "$SKIP"; then return 1; fi
  if [ "$EXTRA_ALL" -eq 1 ]; then in_list "$name" "$ALL_PHASES"; return; fi
  in_list "$name" "$DEFAULT_PHASES"
}

# ---------------------------------------------------------------- where is it
expand() {                            # ~ and relative → absolute
  local p="$1"
  case "$p" in "~"/*) p="$HOME/${p#\~/}" ;; esac
  case "$p" in /*) printf '%s' "$p" ;; *) printf '%s' "$PWD/$p" ;; esac
}

find_root() {
  local c
  if [ -n "${SWIFTTAILOR_ROOT:-}" ]; then expand "$SWIFTTAILOR_ROOT" | sed 's:/*$::'; return; fi
  for c in "$REPO/../garment-gen" "$HOME/ai-space/garment-gen" "$HOME/garment-gen" "$HOME/garment-gen/garment-gen"; do
    if [ -d "$c" ]; then (cd "$c" && pwd) | sed 's:/*$::'; return; fi
  done
  printf '%s' ""    # nothing on this box
}

ROOT="$(find_root)"
ENV_NAME="${SWIFTTAILOR_ENV:-swifttailor}"
HF="${HF_HOME:-$HOME/.cache/huggingface}"

size_of() {                           # size_of <path> → "8.2G"
  if [ -e "$1" ]; then du -sh "$1" 2>/dev/null | cut -f1; else printf '%s' "-"; fi
}
size_kb() {
  if [ -e "$1" ]; then du -sk "$1" 2>/dev/null | cut -f1; else printf '0'; fi
}

# an env directory, so its size can be shown and its links cleaned
find_env_dir() {
  local p=""
  if command -v conda >/dev/null 2>&1; then
    p="$(conda env list --json 2>/dev/null \
         | python3 -c 'import json,sys;n=sys.argv[1];print(next((e for e in json.load(sys.stdin).get("envs",[]) if e.rstrip("/").endswith("/envs/"+n)), ""))' "$ENV_NAME" 2>/dev/null)"
  fi
  if [ -z "$p" ] && [ -n "${CONDA_PREFIX:-}" ]; then
    case "$CONDA_PREFIX" in */envs/"$ENV_NAME") p="$CONDA_PREFIX" ;; esac
  fi
  if [ -z "$p" ] && [ -n "${SWIFTTAILOR_PYTHON:-}" ]; then
    case "$SWIFTTAILOR_PYTHON" in */envs/"$ENV_NAME"/bin/python*) p="${SWIFTTAILOR_PYTHON%%/bin/python*}" ;; esac
  fi
  if [ -z "$p" ]; then
    for c in "$HOME/miniconda3/envs/$ENV_NAME" "$HOME/anaconda3/envs/$ENV_NAME" "$HOME/miniforge3/envs/$ENV_NAME" "/opt/conda/envs/$ENV_NAME"; do
      if [ -d "$c" ]; then p="$c"; break; fi
    done
  fi
  printf '%s' "$p"
}
ENV_DIR="$(find_env_dir)"

# ---------------------------------------------------------------- deleting
guard() {                             # refuse the paths a bug would regret
  local p="$1"
  case "$p" in
    ""|"/"|"$HOME"|"$HOME/"|"$REPO"|"$REPO/")
      bad "refusing to delete $p"; exit 1 ;;
  esac
  case "$p" in
    "$REPO"/var|"$REPO"/backend/data|"$REPO"/backend/app)
      bad "refusing to delete $p — that is the studio, not the model"; exit 1 ;;
  esac
  if [ "${#p}" -lt 8 ]; then bad "refusing to delete the very short path $p"; exit 1; fi
}

declare -A COUNTED_KB=()

note_kb() {                            # note_kb <path> <kb> — no double counting
  local p="$1" add="$2" k
  # already inside something counted: those bytes are in the total already
  for k in "${!COUNTED_KB[@]}"; do
    case "$p" in "$k"/*) return 0 ;; esac
  done
  # a parent of something counted. Its size *now* only contains the children that
  # are still on disk — in a dry run that is all of them, in a real run some are
  # already gone and their bytes must stay counted. Hence: subtract the living,
  # keep the dead.
  for k in "${!COUNTED_KB[@]}"; do
    case "$k" in
      "$p"/*)
        if [ -e "$k" ]; then add=$((add - COUNTED_KB[$k])); unset 'COUNTED_KB[$k]'; fi
        ;;
    esac
  done
  [ "$add" -lt 0 ] && add=0
  COUNTED_KB["$p"]="$add"
  FREED_KB=$((FREED_KB + add))
}

remove() {                            # remove <path> <label>
  local p="$1" label="$2" kb
  [ -e "$p" ] || { return 1; }
  guard "$p"
  kb="$(size_kb "$p")"
  if [ "$CONFIRM" -eq 1 ]; then
    rm -rf -- "$p"
    if [ -e "$p" ]; then bad "  could not remove $p"; return 1; fi
    say "  ${GRN}deleted${OFF}  $label  ${DIM}$p · $(kb_human "$kb")${OFF}"
  else
    say "  ${YEL}would delete${OFF}  $label  ${DIM}$p · $(kb_human "$kb")${OFF}"
  fi
  note_kb "$p" "$kb"
  DONE+=("$label")
  return 0
}

kb_human() {
  local kb="$1"
  if [ "$kb" -ge 1048576 ]; then awk -v k="$kb" 'BEGIN{printf "%.1fG", k/1048576}'
  elif [ "$kb" -ge 1024 ]; then awk -v k="$kb" 'BEGIN{printf "%.0fM", k/1024}'
  else printf '%sK' "$kb"; fi
}

skip() {                              # skip <path> <why>
  if [ -e "$1" ]; then
    LEFT+=("$2")
    say "  ${DIM}keeping${OFF}      $2  ${DIM}$1 — $3${OFF}"
  fi
}

# ---------------------------------------------------------------- the plan
say ""
say "${B}fitme studio · teardown${OFF}"
say "${DIM}repo      $REPO${OFF}"
if [ -n "$ROOT" ]; then
  say "${DIM}checkout  $ROOT${OFF}"
else
  say "${DIM}checkout  ${YEL}none on this box${OFF}${DIM} — nothing to remove but caches${OFF}"
fi
if [ -n "$ENV_DIR" ]; then
  say "${DIM}env       $ENV_DIR${OFF}"
else
  say "${DIM}env       ${YEL}no conda env named $ENV_NAME${OFF}"
fi
say ""

# -- weights ---------------------------------------------------------------
if want_phase weights; then
  if [ -n "$ROOT" ] && [ -d "$ROOT/weights" ]; then
    say "${B}weights${OFF}  ${DIM}the model itself${OFF}"
    remove "$ROOT/weights" "weights/" || warn "  (weights/ is not there)"
  elif [ -n "$ROOT" ]; then
    say "${B}weights${OFF}  ${DIM}none — $ROOT/weights does not exist${OFF}"
  fi
fi

# -- tokenizer / source of the 2B VLM --------------------------------------
if want_phase tokenizer; then
  if [ -n "$ROOT" ] && [ -d "$ROOT/cache" ]; then
    for d in "$ROOT"/cache/InternVL3-2B*; do
      [ -d "$d" ] || continue
      say ""
      say "${B}tokenizer${OFF}  ${DIM}InternVL3-2B tokenizer + source${OFF}"
      break
    done
    for d in "$ROOT"/cache/InternVL3-2B*; do
      [ -d "$d" ] && remove "$d" "cache/$(basename "$d")"
    done
    # upstream keeps run output here too — not ours to judge, so say so
    for d in "$ROOT"/cache/*; do
      [ -e "$d" ] || continue
      case "$(basename "$d")" in InternVL3-2B*) continue ;; esac
      skip "$d" "$(basename "$d")" "not a model file"
    done
  fi
fi

# -- GarmentCode -----------------------------------------------------------
if want_phase gccheckout; then
  GC=""
  [ -n "${SWIFTTAILOR_GC_ROOT:-}" ] && GC="$(expand "$SWIFTTAILOR_GC_ROOT")"
  [ -z "$GC" ] && [ -n "$ROOT" ] && [ -d "$ROOT/GarmentCode" ] && GC="$ROOT/GarmentCode"
  if [ -n "$GC" ] && [ -d "$GC" ]; then
    say ""
    say "${B}GarmentCode${OFF}  ${DIM}stage 2 imports pygarment from here${OFF}"
    remove "$GC" "GarmentCode/"
  fi
fi

# -- conda env -------------------------------------------------------------
if want_phase env; then
  say ""
  if [ -z "$ENV_DIR" ] && ! command -v conda >/dev/null 2>&1; then
    say "${B}env${OFF}  ${DIM}no conda here and no env called $ENV_NAME — nothing to remove${OFF}"
  else
    say "${B}env${OFF}  ${DIM}$ENV_NAME — torch, transformers, hydra${OFF}"
    if [ -n "$ENV_DIR" ]; then
      kb="$(size_kb "$ENV_DIR")"
      if [ "$CONFIRM" -eq 1 ]; then
        if command -v conda >/dev/null 2>&1 && conda env remove -n "$ENV_NAME" -y >/dev/null 2>&1; then
          say "  ${GRN}deleted${OFF}  env $ENV_NAME  ${DIM}$ENV_DIR · $(kb_human "$kb")${OFF}"
          note_kb "$ENV_DIR" "$kb"
          DONE+=("env $ENV_NAME")
        elif [ -d "$ENV_DIR" ]; then
          # conda is missing or wedged: the env is still just a directory, but it
          # has to look like a conda env before we rm it
          case "$ENV_DIR" in
            */envs/"$ENV_NAME") remove "$ENV_DIR" "env $ENV_NAME" || warn "  could not remove $ENV_DIR" ;;
            *) bad "  $ENV_DIR does not look like a conda env — remove it yourself" ;;
          esac
        fi
      else
        say "  ${YEL}would delete${OFF}  env $ENV_NAME  ${DIM}$ENV_DIR · $(kb_human "$kb")${OFF}"
        say "  ${DIM}              conda env remove -n $ENV_NAME -y${OFF}"
        note_kb "$ENV_DIR" "$kb"
        DONE+=("env $ENV_NAME")
      fi
    else
      warn "  conda knows of no env called $ENV_NAME — remove it by hand if it lives elsewhere:"
      warn "    conda env list --json | python3 -m json.tool | grep -i '$ENV_NAME'"
    fi
  fi
fi

# -- stale editable installs ----------------------------------------------
# `pip install -e GarmentCode` leaves a link into the checkout. Deleting the
# checkout leaves the link pointing at nothing, and then every import in that
# env raises FileNotFoundError instead of ImportError — so clear them while the
# env still exists.
if want_phase residue; then
  targets=""
  [ -n "$ROOT" ] && targets="$ROOT"
  [ -n "${GC:-}" ] && targets="$targets $GC"

  if want_phase env && [ -n "$ENV_DIR" ] && [ -d "$ENV_DIR" ]; then
    # the links live in that env's site-packages, which this run deletes anyway
    say ""
    say "${B}residue${OFF}  ${DIM}nothing separate — the $ENV_NAME env goes with it${OFF}"
  else
    hits=""
    if [ -n "$ENV_DIR" ] && [ -n "$targets" ]; then
      for sp in "$ENV_DIR"/lib/python*/site-packages; do
        [ -d "$sp" ] || continue
        for f in "$sp"/__editable__* "$sp"/*.egg-link "$sp"/*.pth; do
          [ -f "$f" ] || continue
          for t in $targets; do
            if grep -qF -- "$t" "$f" 2>/dev/null; then hits="$hits$f"$'\n'; break; fi
          done
        done
      done
    fi
    if [ -n "$hits" ]; then
      say ""
      say "${B}residue${OFF}  ${DIM}editable installs pointing into removed directories${OFF}"
      while IFS= read -r f; do
        [ -n "$f" ] || continue
        if [ "$CONFIRM" -eq 1 ]; then
          rm -f -- "$f" && say "  ${GRN}deleted${OFF}  $(basename "$f")  ${DIM}$f${OFF}"
        else
          say "  ${YEL}would delete${OFF}  $(basename "$f")  ${DIM}$f${OFF}"
        fi
      done < <(printf '%s' "$hits" | sort -u)
    fi
  fi
fi

# -- huggingface / torch caches -------------------------------------------
if want_phase hfcache; then
  say ""
  say "${B}caches${OFF}  ${DIM}$HF and ~/.cache/torch${OFF}"
  found=0
  seen=""
  for d in "$HF"/models--*InternVL* "$HF"/models--*internvl* "$HF"/models--*OpenGVLab*; do
    [ -e "$d" ] || continue
    # the three globs overlap; one directory must not be listed twice
    real="$(cd "$d" 2>/dev/null && pwd)" || continue
    case " $seen " in *" $real "*) continue ;; esac
    seen="$seen $real"
    remove "$d" "$(basename "$d")" && found=1
  done
  if [ -d "$HOME/.cache/torch/hub/checkpoints" ]; then
    remove "$HOME/.cache/torch/hub/checkpoints" "torch hub checkpoints" && found=1
  fi
  [ "$found" -eq 0 ] && say "  ${DIM}nothing cached under those names${OFF}"
fi

# -- rendered patterns ----------------------------------------------------
if want_phase jobs; then
  say ""
  say "${B}outputs${OFF}  ${DIM}rendered patterns, specs and logs${OFF}"
  if [ -d "$BACKEND/var/jobs" ]; then
    n="$(find "$BACKEND/var/jobs" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')"
    say "  ${DIM}$n job directories${OFF}"
    remove "$BACKEND/var/jobs" "var/jobs/"
  else
    say "  ${DIM}nothing rendered${OFF}"
  fi
fi

# -- .env ------------------------------------------------------------------
if want_phase envfile; then
  ENVFILE="$BACKEND/.env"
  say ""
  say "${B}config${OFF}  ${DIM}$ENVFILE${OFF}"
  if [ -f "$ENVFILE" ]; then
    if grep -qE '^(SWIFTTAILOR_|FITME_ENGINE)' "$ENVFILE" 2>/dev/null; then
      if [ "$CONFIRM" -eq 1 ]; then
        cp -- "$ENVFILE" "$ENVFILE.bak"
        python3 - "$ENVFILE" <<'PY'
import re, sys
p = sys.argv[1]
lines = open(p).read().splitlines(True)
out, n = [], 0
for line in lines:
    if re.match(r'^(SWIFTTAILOR_|FITME_ENGINE)', line):
        out.append('# removed with the model: ' + line); n += 1
    else:
        out.append(line)
open(p, 'w').writelines(out)
print(f"  \033[32mcommented\033[0m out {n} model line(s)  \033[2mbackup: {p}.bak\033[0m")
PY
        DONE+=(".env")
      else
        say "  ${YEL}would comment out${OFF}  $(grep -cE '^(SWIFTTAILOR_|FITME_ENGINE)' "$ENVFILE") model line(s)  ${DIM}(backup kept as .env.bak)${OFF}"
      fi
    else
      say "  ${DIM}no SWIFTTAILOR_* lines — nothing to change${OFF}"
    fi
  else
    say "  ${DIM}no .env (it is git-ignored; only exists on the GPU box)${OFF}"
  fi
fi

# -- the clone itself ------------------------------------------------------
if want_phase checkout; then
  say ""
  say "${B}checkout${OFF}  ${DIM}the garment-gen clone${OFF}"
  if [ -n "$ROOT" ] && [ -d "$ROOT" ]; then
    if [ -d "$ROOT/.git" ]; then say "  ${DIM}it is a git clone — you can re-clone it, the weights are the slow part${OFF}"; fi
    remove "$ROOT" "garment-gen/"
  else
    say "  ${DIM}no checkout here${OFF}"
  fi
fi

# ---------------------------------------------------------------- summary
say ""
if [ "${#DONE[@]}" -eq 0 ] && [ "$FREED_KB" -eq 0 ]; then
  say "${DIM}nothing to remove — this box has no model installed.${OFF}"
fi
if [ "${#LEFT[@]}" -gt 0 ]; then
  say "${DIM}kept: ${LEFT[*]}${OFF}"
fi

if [ "$FREED_KB" -gt 0 ]; then
  if [ "$CONFIRM" -eq 1 ]; then
    say "${B}freed $(kb_human "$FREED_KB")${OFF}"
  else
    say "${B}this would free $(kb_human "$FREED_KB")${OFF}  ${DIM}— rerun with --yes to do it${OFF}"
  fi
fi

# a hook for scripts/uninstall.sh: the human summary above is not parseable, and
# the caller has to fold this total into its own
if [ -n "${FITME_TEARDOWN_TOTAL:-}" ]; then
  printf '%s\n' "$FREED_KB" > "$FITME_TEARDOWN_TOTAL" 2>/dev/null || true
fi

say ""
say "${DIM}the studio itself is untouched. check it says so:${OFF}"
say "  cd $BACKEND && python -m app.cli check    ${DIM}# engine mock / \"No checkout\" is the expected answer now${OFF}"
say "  make run                                  ${DIM}# console, catalog, garments.json, mock runs — all still work${OFF}"
say ""
