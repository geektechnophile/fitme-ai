"""The local server: storage layout, metadata database, FIFO job queue and REST API.

One process serves the mobile/test client on the shopper's machine. Everything lands in one
data root:

    <root>/avatars/<avatar_id>/   body.npz, measurements.json, avatar.glb
    <root>/gallery/<outfit_id>/   outfit.json, outfit.glb, look_*.jpg, thumbnail.jpg
    <root>/jobs/<job_id>/         job.json, telemetry.json and the template's artifacts

Run `python -m fitme.server --probe` to confirm the runtime, `--seed-gallery` to fill the
gallery from the catalogue and any built garments, and `--port 8080` to serve.

The queue runs one job at a time (NFR-01: a single active GPU job) through
`python -m fitme.worker`, so any job the worker speaks is a job the server takes.
"""

from __future__ import annotations

STATUSES = ("QUEUED", "RUNNING", "DONE", "NEEDS_REVIEW", "REFUSED", "BROKE")
TERMINAL = ("DONE", "NEEDS_REVIEW", "REFUSED", "BROKE")
# the worker's exit codes decide the terminal status
EXIT_STATUS = {0: "DONE", 3: "NEEDS_REVIEW", 2: "REFUSED", 1: "BROKE"}
APP_SCHEMA = "1.0"
