#!/usr/bin/env bash
# Create a local pip/venv environment -- the no-conda path.
#
#   bash scripts/bootstrap.sh              # venv + editable install with CAD extras
#   bash scripts/bootstrap.sh --dev        # + pytest, ruff, pyyaml
#   bash scripts/bootstrap.sh --minimal    # core only (pydantic), no CAD extras
#   bash scripts/bootstrap.sh --force      # recreate an existing .venv
#
# This is what the tests and scripts/demo.sh run in; it needs no GPU, no conda,
# no Blender, and no model. The per-stage conda environments (env_vlm, env_cad,
# env_pygarment, ...) are a separate, opt-in thing: bash scripts/create_envs.sh
set -euo pipefail

cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
VENV="${FITME_VENV:-.venv}"
EXTRAS="cad"
FORCE=0

for arg in "$@"; do
  case "$arg" in
    --dev) EXTRAS="cad,dev" ;;
    --minimal) EXTRAS="" ;;
    --force) FORCE=1 ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "bootstrap: unknown argument $arg" >&2; exit 2 ;;
  esac
done

if [ "$FORCE" = 1 ] && [ -d "$VENV" ]; then
  echo "bootstrap: removing $VENV"
  rm -rf "$VENV"
fi

if [ ! -d "$VENV" ]; then
  echo "bootstrap: creating $VENV with $PY ($("$PY" -V 2>&1))"
  "$PY" -m venv "$VENV"
fi

PIP="$VENV/bin/pip"
PY_BIN="$VENV/bin/python"

"$PIP" install -q --upgrade pip
if [ -n "$EXTRAS" ]; then
  echo "bootstrap: pip install -e '.[$EXTRAS]'"
  "$PIP" install -q -e ".[$EXTRAS]"
else
  echo "bootstrap: pip install -e ."
  "$PIP" install -q -e .
fi

# Local-only env file (gitignored): never commit a filled one.
if [ ! -f .env ] && [ -f .env.example ]; then
  cp .env.example .env
  echo "bootstrap: wrote .env from .env.example (gitignored)"
fi

echo
"$PY_BIN" -V
"$PY_BIN" -c "import pydantic, shapely, ezdxf, reportlab; print('cad stack ok')"
echo "bootstrap: done. Activate with:  source $VENV/bin/activate"
echo "           or run directly:      $VENV/bin/python -m pipeline.orchestrator --help"
"$PY_BIN" scripts/doctor.py || true
