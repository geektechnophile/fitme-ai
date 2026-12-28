#!/usr/bin/env bash
# End-to-end demo: prompt -> spec -> panels -> AAMA DXF + 1:1 PDF + sim mesh.
#
#   bash scripts/demo.sh                    # shirt, default runs dir
#   bash scripts/demo.sh examples/prompt_tee.txt
#   FITME_STEPS=all bash scripts/demo.sh    # also plan the Blender stages
#
# Requires: pip install -e '.[cad]'   (and Blender on PATH for the 3D stages)
set -euo pipefail

cd "$(dirname "$0")/.."
INPUT="${1:-examples/prompt_shirt.txt}"
STEPS="${FITME_STEPS:-spec,panels,cad}"
PY="${PYTHON:-python3}"

echo "== environment =="
"$PY" scripts/doctor.py || true

echo
echo "== plan (dry run) =="
"$PY" -m pipeline.orchestrator run --input "$INPUT" --steps "$STEPS" --dry-run --job-id demo-plan || true

echo
echo "== run =="
JOB="$("$PY" -m pipeline.orchestrator run --input "$INPUT" --steps "$STEPS" \
        | tee /dev/stderr | sed -n 's/^job: \(.*\)  (staged.*/\1/p')"
echo
if [ -n "${JOB:-}" ]; then
  "$PY" -m pipeline.orchestrator status --job "$JOB"
  echo
  echo "artifacts in $JOB:"
  ls -1 "$JOB" "$JOB"/qa "$JOB"/sim 2>/dev/null | sed 's/^/  /'
else
  echo "run did not report a job directory; check the output above" >&2
  exit 1
fi
