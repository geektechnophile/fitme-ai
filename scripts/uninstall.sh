#!/usr/bin/env bash
# fitme studio · remove everything: the model, its environment, and this project
#
#   bash scripts/uninstall.sh                    dry run: the whole plan, and how big
#   bash scripts/uninstall.sh --yes              do it (asks you to type DELETE)
#   bash scripts/uninstall.sh --yes --force      do it, no prompt (scripts, CI)
#
#   bash scripts/uninstall.sh --model-only       only the GPU side
#   bash scripts/uninstall.sh --project-only     only this checkout
#   bash scripts/uninstall.sh --keep-repo        model + local state, keep the code
#
# Phases, in order:
#   server   stop a running `uvicorn app.main` — it holds the files open
#   model    weights, InternVL tokenizer, GarmentCode, conda env, HF/torch caches
#            and the garment-gen clone       (scripts/teardown-model.sh --all)
#   state    this checkout's local state: backend/var, backend/.venv, .env, caches,
#            node_modules, __pycache__, *.egg-info
#   rc       anything you added to a shell profile — REPORTED, never edited
#   repo     the checkout itself, .git included — this is the one that asks you to
#            type DELETE
#
# Nothing here is reversible by this script. Your commits are on the remote branch;
# the weights and the venv re-download, the rendered patterns do not — say
# --keep-repo if you want to keep those.
#
# Exit codes: 0 done or nothing to do · 1 refused (bad path / aborted) · 2 bad args.

set -uo pipefail

# the header comment is the help text, verbatim — and nothing after it
usage() { awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"; }

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
REPO="$(cd "$(dirname "$SELF")/.." && pwd)"
BACKEND="$REPO/backend"

CONFIRM=0
FORCE=0
DO_SERVER=1
DO_MODEL=1
DO_STATE=1
DO_RC=1
DO_REPO=1

while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes|-y)       CONFIRM=1 ;;
    --force|-f)     FORCE=1 ;;
    --dry-run)      CONFIRM=0 ;;
    --model-only)   DO_SERVER=0; DO_MODEL=1; DO_STATE=0; DO_RC=0; DO_REPO=0 ;;
    --project-only) DO_SERVER=1; DO_MODEL=0; DO_STATE=1; DO_RC=1; DO_REPO=1 ;;
    --keep-repo)    DO_SERVER=1; DO_MODEL=1; DO_STATE=1; DO_RC=1; DO_REPO=0 ;;
    -h|--help)      usage; exit 0 ;;
    *)              echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  B=$'\033[1m'; DIM=$'\033[2m'; RED=$'\033[31m'; GRN=$'\033[32m'
  YEL=$'\033[33m'; OFF=$'\033[0m'
else
  B=""; DIM=""; RED=""; GRN=""; YEL=""; OFF=""
fi

FREED_KB=0
DONE=()
declare -A COUNTED_KB=()

say()  { printf '%s\n' "$*"; }
warn() { printf '%s%s%s\n' "$YEL" "$*" "$OFF"; }
bad()  { printf '%s%s%s\n' "$RED" "$*" "$OFF"; }

size_kb()  { if [ -e "$1" ]; then du -sk "$1" 2>/dev/null | cut -f1; else printf '0'; fi; }
kb_human() {
  local kb="$1"
  if [ "$kb" -ge 1048576 ]; then awk -v k="$kb" 'BEGIN{printf "%.1fG", k/1048576}'
  elif [ "$kb" -ge 1024 ]; then awk -v k="$kb" 'BEGIN{printf "%.0fM", k/1024}'
  elif [ "$kb" -ge 1 ]; then printf '%sK' "$kb"
  else printf 'empty'; fi
}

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

guard() {                              # refuse the paths a bug would regret
  local p="$1"
  case "$p" in
    ""|"/"|"$HOME"|"$HOME/"|"${HOME%/}")
      bad "  refusing to delete $p"; exit 1 ;;
  esac
  if [ "${#p}" -lt 10 ]; then bad "  refusing to delete the very short path $p"; exit 1; fi
  # never the studio's own source, even by accident. Byte-code caches inside
  # the source tree are state, so they are the one thing exempt here.
  case "$p" in
    */__pycache__|*/__pycache__/*) return 0 ;;
  esac
  case "$p" in
    */backend/app|*/backend/app/*|*/backend/data|*/backend/tests|*/backend/tests/*)
      bad "  refusing to delete $p — that is source, not state"; exit 1 ;;
  esac
}

remove() {                             # remove <path> <label> [--force-ok]
  local p="$1" label="$2" kb
  [ -e "$p" ] || return 1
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

# the one interaction that cannot be deferred: if the checkout is in scope and we
# are not on a terminal, there is no way to ask, and half an uninstall is worse
# than none. Check it before the first file moves.
if [ "$DO_REPO" -eq 1 ] && [ "$CONFIRM" -eq 1 ] && [ "$FORCE" -eq 0 ] && [ ! -t 0 ]; then
  bad "not a terminal, so the checkout cannot be confirmed — pass --force to skip the prompt"
  exit 1
fi

# ------------------------------------------------------------------ heading
say ""
say "${B}fitme studio · uninstall${OFF}"
say "${DIM}checkout  $REPO${OFF}"
if [ "$DO_REPO" -eq 1 ]; then
  say "${DIM}scope     the model, its environment, and this checkout${OFF}"
elif [ "$DO_MODEL" -eq 1 ] && [ "$DO_STATE" -eq 1 ]; then
  say "${DIM}scope     the model, its environment, local state — the code stays${OFF}"
elif [ "$DO_MODEL" -eq 1 ]; then
  say "${DIM}scope     the model and its environment only${OFF}"
else
  say "${DIM}scope     this checkout only${OFF}"
fi
[ "$CONFIRM" -eq 1 ] || say "${DIM}dry run   nothing is deleted — add --yes${OFF}"
say ""

# ------------------------------------------------------------------ server
studio_pids() {                        # uvicorn processes started from this checkout
  local p cwd
  for p in $(pgrep -f 'uvicorn app.main' 2>/dev/null); do
    cwd="$(readlink -f "/proc/$p/cwd" 2>/dev/null)" || continue
    case "$cwd" in "$REPO"|"$REPO"/*) printf '%s ' "$p" ;; esac
  done | sed 's/ *$//'
}

if [ "$DO_SERVER" -eq 1 ]; then
  pids="$(studio_pids)"
  if [ -n "$pids" ]; then
    say "${B}server${OFF}  ${DIM}uvicorn is serving (pid $pids)${OFF}"
    if [ "$CONFIRM" -eq 1 ]; then
      # shellcheck disable=SC2086
      kill $pids 2>/dev/null
      for _ in 1 2 3 4 5 6 7 8 9 10; do
        [ -n "$(studio_pids)" ] || break
        sleep 1
      done
      if [ -n "$(studio_pids)" ]; then
        for p in $(studio_pids); do kill -9 "$p" 2>/dev/null; done
        say "  ${GRN}stopped${OFF}  (SIGKILL after 10 s)"
      else
        say "  ${GRN}stopped${OFF}  pid $pids"
      fi
    else
      say "  ${YEL}would stop${OFF}  pid $pids  ${DIM}(SIGTERM, then SIGKILL after 10 s)${OFF}"
    fi
  else
    say "${B}server${OFF}  ${DIM}not running${OFF}"
  fi
fi

# ------------------------------------------------------------------ model
if [ "$DO_MODEL" -eq 1 ]; then
  say ""
  TEARDOWN="$REPO/scripts/teardown-model.sh"
  if [ -f "$TEARDOWN" ]; then
    TEARDOWN_ARGS=(--all --skip jobs)
    [ "$CONFIRM" -eq 1 ] && TEARDOWN_ARGS+=(--yes)
    TOTAL_FILE="$(mktemp "${TMPDIR:-/tmp}/fitme-model-total.XXXXXX")"
    # the model half is one script; it owns the judgement about what is a model
    # file and what is yours, so this delegates instead of re-deriving it
    FITME_TEARDOWN_TOTAL="$TOTAL_FILE" NO_COLOR=1 bash "$TEARDOWN" "${TEARDOWN_ARGS[@]}" \
      | sed -e '/^fitme studio · teardown$/d' -e '/^repo      /d' \
            -e '/^the studio itself is untouched/d' \
            -e '/^nothing to remove — this box has no model installed\./d' \
            -e '/^  cd .*app\.cli check/d' -e '/^  make run /d' \
      | sed -e '/^[[:space:]]*$/d' -e 's/^/  /'
    # the model half keeps its own books; fold its total into the one at the end
    if [ -s "$TOTAL_FILE" ]; then
      note_kb "<the model>" "$(cat "$TOTAL_FILE")"
    fi
    rm -f -- "$TOTAL_FILE"
  else
    say "${B}model${OFF}  ${DIM}no teardown script — the GPU half is already gone${OFF}"
  fi
fi

# ------------------------------------------------------------------ state
if [ "$DO_STATE" -eq 1 ]; then
  say ""
  say "${B}state${OFF}  ${DIM}what this checkout built for itself${OFF}"
  found=0
  remove "$BACKEND/var"          "rendered patterns, specs, logs (backend/var)" && found=1
  remove "$BACKEND/.venv"        "studio venv"                                  && found=1
  remove "$BACKEND/.env"         ".env"                                         && found=1
  remove "$BACKEND/.env.bak"     ".env.bak"                                     && found=1
  for d in "$BACKEND"/*.egg-info "$BACKEND"/.pytest_cache "$REPO"/.pytest_cache \
           "$REPO"/node_modules "$REPO"/.venv "$REPO"/.venv-fitme "$REPO"/venv; do
    [ -e "$d" ] || continue
    remove "$d" "$(basename "$d")" && found=1
  done
  # byte-code caches anywhere in the tree
  if [ -d "$REPO" ]; then
    while IFS= read -r d; do
      remove "$d" "$(basename "$d")" && found=1
    done < <(find "$REPO" \( -name .venv -o -name venv -o -name node_modules -o -name .git \) -prune \
                  -o -name __pycache__ -type d -print 2>/dev/null | sort)
  fi
  [ "$found" -eq 0 ] && say "  ${DIM}nothing — already clean${OFF}"
fi

# ------------------------------------------------------------------ profiles
if [ "$DO_RC" -eq 1 ]; then
  say ""
  say "${B}shell${OFF}  ${DIM}lines you added by hand — reported, never edited${OFF}"
  hits=0
  for f in "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.profile" "$HOME/.zshrc" "$HOME/.zprofile"; do
    [ -f "$f" ] || continue
    while IFS=: read -r line text; do
      [ -n "${line:-}" ] || continue
      say "  ${YEL}line $line${OFF}  ${DIM}$f${OFF}"
      say "    ${DIM}$text${OFF}"
      hits=$((hits + 1))
    done < <(grep -nE 'SWIFTTAILOR|garment-gen|GarmentCode|fitme' "$f" 2>/dev/null | cut -d: -f1,2-)
  done
  for svc in "$HOME/.config/systemd/user/"*.service /etc/systemd/system/*fitme*.service \
             /etc/systemd/system/*studio*.service; do
    [ -f "$svc" ] || continue
    if grep -qiE 'fitme|uvicorn app\.main' "$svc" 2>/dev/null; then
      say "  ${YEL}service${OFF}  ${DIM}$svc${OFF}"
      hits=$((hits + 1))
    fi
  done
  if [ "$hits" -eq 0 ]; then
    say "  ${DIM}nothing found in ~/.bashrc, ~/.profile, ~/.zshrc or systemd${OFF}"
  else
    say "  ${DIM}delete those lines yourself; this script does not edit profiles${OFF}"
  fi
fi

# ------------------------------------------------------------------ the checkout
if [ "$DO_REPO" -eq 1 ]; then
  say ""
  say "${B}checkout${OFF}  ${DIM}$REPO — the code, the git history, everything${OFF}"

  if [ ! -d "$REPO" ]; then
    say "  ${DIM}already gone${OFF}"
  elif [ ! -f "$REPO/backend/app/main.py" ] && [ "$FORCE" -eq 0 ]; then
    bad "  $REPO does not look like the studio (no backend/app/main.py)"
    bad "  refusing to rm -rf it — pass --force if you are sure"
    exit 1
  else
    # measured now, and note_kb accounts for the children already deleted above:
    # whatever this phase can still add is what the state phase left behind
    kb="$(size_kb "$REPO")"
    if [ "$CONFIRM" -eq 0 ]; then
      say "  ${YEL}would delete${OFF}  the checkout  ${DIM}$REPO · $(kb_human "$kb")${OFF}"
      note_kb "$REPO" "$kb"
      DONE+=("checkout")
    else
      ok=1
      if [ "$FORCE" -eq 0 ]; then
        if [ -t 0 ]; then
          warn "  this deletes $REPO and its .git — there is no undo here."
          warn "  your commits are on the remote branch; nothing else is."
          printf '  type DELETE to continue: '
          read -r answer || answer=""
          [ "$answer" = "DELETE" ] || ok=0
        else
          bad "  not a terminal, so you cannot be asked to confirm — pass --force"
          ok=0
        fi
      fi
      if [ "$ok" -eq 1 ]; then
        note_kb "$REPO" "$kb"
        cd /tmp || cd "$HOME" || true          # never stand inside what is going
        rm -rf -- "$REPO"
        if [ -e "$REPO" ]; then
          bad "  could not remove $REPO"
          exit 1
        fi
        say "  ${GRN}deleted${OFF}  the checkout  ${DIM}$REPO · $(kb_human "$kb")${OFF}"
        DONE+=("checkout")
      else
        say ""
        bad "aborted — nothing in the repo phase was touched."
        [ "${#DONE[@]}" -gt 0 ] && warn "the phases before it already ran."
        exit 1
      fi
    fi
  fi
fi

# ------------------------------------------------------------------ summary
say ""
if [ "$FREED_KB" -gt 0 ]; then
  if [ "$CONFIRM" -eq 1 ]; then
    say "${B}freed $(kb_human "$FREED_KB")${OFF}"
  else
    say "${B}this would free $(kb_human "$FREED_KB")${OFF}  ${DIM}— rerun with --yes to do it${OFF}"
  fi
else
  say "${DIM}nothing to remove${OFF}"
fi

if [ "$CONFIRM" -eq 1 ] && [ "$DO_REPO" -eq 1 ] && [ ! -d "$REPO" ]; then
  say ""
  say "${DIM}gone. what is left on this box is the conda install itself, the NVIDIA${OFF}"
  say "${DIM}driver and nothing of ours — both are the OS's business, not this repo's.${OFF}"
  say ""
  say "${DIM}to come back:${OFF}  git clone <remote> fitme-ai && cd fitme-ai/backend && make install"
  say "${DIM}the model:${OFF}      docs/GPU-DEPLOY.md steps 1-5   ${DIM}(15 min of download)${OFF}"
fi
say ""
