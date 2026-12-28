#!/usr/bin/env bash
# Create the per-stage conda environments declared in config/envs.toml.
#
#   bash scripts/create_envs.sh                 # create every env that is missing
#   bash scripts/create_envs.sh --list          # what would be created, and why
#   bash scripts/create_envs.sh --only env_cad,env_vlm
#   bash scripts/create_envs.sh --dry-run       # print the commands, change nothing
#   bash scripts/create_envs.sh --force         # recreate envs that already exist
#   bash scripts/create_envs.sh --no-install-repo
#
# One env per task, matching config/envs.toml: env_vlm (Stage 1), env_cad
# (Stage 3), env_pygarment / env_sewformer / env_neuraltailor (Stage 2 models),
# env_motion (optional MDM), env_blender (pip bpy). A full Blender install is
# still the recommended path for Stages 4/5 -- see envs/env_blender.yml.
set -euo pipefail

cd "$(dirname "$0")/.."
ENV_DIR="envs"
ENVS=()
ONLY=""
FORCE=0
DRY_RUN=0
LIST_ONLY=0
INSTALL_REPO=1
TOOL=""

usage() { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; }

while [ "$#" -gt 0 ]; do
  case "$1" in
    --list) LIST_ONLY=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --force) FORCE=1 ;;
    --no-install-repo) INSTALL_REPO=0 ;;
    --only) shift; ONLY="${1:-}" ;;
    --only=*) ONLY="${1#*=}" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "create_envs: unknown argument $1" >&2; usage; exit 2 ;;
  esac
  shift
done
if [ -n "${FITME_ONLY:-}" ]; then ONLY="${ONLY:-$FITME_ONLY}"; fi
find_tool() {
  for candidate in conda mamba micromamba; do
    if command -v "$candidate" >/dev/null 2>&1; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

meta() {  # meta <file> <key>  -> first token of the value (drops trailing notes)
  sed -n "s/^# fitme: ${2} *= *//p" "$1" | head -1 | awk '{print $1}'
}

list_envs() {
  echo "envs/ (from config/envs.toml)"
  for file in "$ENV_DIR"/*.yml; do
    name="$(basename "$file" .yml)"
    stage="$(meta "$file" stage)"
    license="$(meta "$file" license)"
    printf "  %-16s stage=%-7s license=%s\n" "$name" "${stage:--}" "${license:--}"
  done
  echo
  echo "recommended minimum: env_cad  (+ nothing else: the offline spec extractor and the"
  echo "procedural panel generator have no model dependencies)"
}

selected() {
  [ -z "$ONLY" ] && return 0
  case ",$ONLY," in *",$1,"*) return 0 ;; *) return 1 ;; esac
}

[ "$LIST_ONLY" = 1 ] && { list_envs; exit 0; }

if ! TOOL="$(find_tool)"; then
  if [ "$DRY_RUN" = 1 ]; then
    echo "create_envs: no package manager found; showing the plan with 'conda' as the executable"
    TOOL="conda"
  else
    echo "create_envs: no conda, mamba or micromamba on PATH." >&2
    echo "  * install Miniforge:  https://github.com/conda-forge/miniforge" >&2
    echo "  * or use the pip/venv path, which needs no conda:" >&2
    echo "      bash scripts/bootstrap.sh" >&2
    echo "  * to see the plan without a package manager: --dry-run" >&2
    exit 1
  fi
fi
if [ "$DRY_RUN" = 1 ]; then echo "create_envs: using $TOOL (dry run)"; else echo "create_envs: using $TOOL"; fi

created=0
skipped=0
failed=0
for file in "$ENV_DIR"/*.yml; do
  name="$(basename "$file" .yml)"
  selected "$name" || continue
  repo="$(meta "$file" install-repo)"
  license="$(meta "$file" license)"

  if [ "$license" != "commercial-safe" ] && [ -n "$license" ]; then
    echo "  note: $name is $license (see LICENSE_AUDIT.md)"
  fi

  exists=0
  if "$TOOL" env list 2>/dev/null | awk '{print $1}' | grep -qx "$name"; then exists=1; fi
  if [ "$exists" = 1 ] && [ "$FORCE" = 0 ]; then
    echo "  [skip] $name already exists (use --force to recreate)"
    skipped=$((skipped + 1))
    continue
  fi

  create_cmd=("$TOOL" env create -f "$file")
  if [ "$exists" = 1 ]; then
    create_cmd=("$TOOL" env create -f "$file" --force)
  fi

  if [ "$DRY_RUN" = 1 ]; then
    echo "  ${create_cmd[*]}"
    if [ "$repo" = "true" ] && [ "$INSTALL_REPO" = 1 ]; then
      echo "  $TOOL run -n $name python -m pip install -e . --no-deps"
    fi
    continue
  fi

  echo "  [create] $name"
  if ! "${create_cmd[@]}"; then
    echo "  [fail]   $name (see the output above)" >&2
    failed=$((failed + 1))
    continue
  fi
  created=$((created + 1))

  if [ "$repo" = "true" ] && [ "$INSTALL_REPO" = 1 ]; then
    echo "  [pip]    $name: pip install -e . --no-deps"
    "$TOOL" run -n "$name" python -m pip install -e . --no-deps >/dev/null || {
      echo "  [warn]   editable install failed in $name (stage modules still run from the repo root)" >&2
    }
  fi
  "$TOOL" run -n "$name" python -c "import sys; print('  [ok]     ' + sys.executable)" || true
done

echo
if [ "$DRY_RUN" = 1 ]; then
  echo "dry run: nothing was created (drop --dry-run to build)"
else
  echo "created $created, skipped $skipped, failed $failed"
fi
cat <<'NEXT'

next:
  1. point config/envs.toml at the envs you built, e.g.

       [stages.cad]
       kind = "conda"
       target = "env_cad"

     [stages.panels]
       kind = "conda"
       target = "env_pygarment"
       backend = "garmentcode"
       license = "academic-nc"

  2. check the wiring:      python scripts/doctor.py
  3. run a job:             bash scripts/demo.sh
NEXT
[ "$failed" -eq 0 ]
