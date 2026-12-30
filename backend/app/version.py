"""Which build is answering.

Every confusing report in this project has had the same first question — "is the
process I am looking at actually the code I just pulled?" — and the answer was a
process listing. So the commit and the start time are part of the API now, and
the console shows the commit in the header lamp's plaque.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PROCESS_STARTED = round(time.time(), 3)


def _git_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):        # pragma: no cover
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


COMMIT = os.environ.get("FITME_COMMIT") or _git_commit() or "unknown"


def info() -> dict[str, object]:
    return {
        "commit": COMMIT,
        "started": PROCESS_STARTED,
        "uptime_seconds": round(time.time() - PROCESS_STARTED, 1),
    }
