"""Run the local server.

    python -m fitme.server --root ~/fitme-data --port 8080
    python -m fitme.server --root ~/fitme-data --probe
    python -m fitme.server --root ~/fitme-data --seed-gallery
    python -m fitme.server --root ~/fitme-data --jobs-only   # queue runner, no HTTP (Phase 6)

The probe confirms the runtime (GPU, Blender, FFmpeg, threads and memory); `--seed-gallery`
fills the gallery from the catalogue plus anything already built; the server itself is the
FIFO job queue, the REST API and the browse page at `/`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from pathlib import Path

from fitme.server.db import Database
from fitme.server.gallery import seed
from fitme.server.queue import JobQueue
from fitme.server.runtime import probe, summary
from fitme.server.storage import DataRoot


def run_jobs_only(db: Database, root: DataRoot, wait_seconds: float | None = None) -> int:
    """The split-topology jobs runner: FIFO queue, no HTTP (Phase 6).

    The queue thread polls the jobs table, so jobs submitted by a separate API
    process (same data volume) are picked up within one poll interval.
    Blocks until interrupted (or `wait_seconds` elapses, for tests).
    """
    queue = JobQueue(db, root)
    queue.start()
    print(f"fitme jobs runner — data in {Path(root.root).resolve()}", flush=True)
    try:
        threading.Event().wait(wait_seconds)
    except KeyboardInterrupt:
        pass
    finally:
        queue.stop()
    return 0


def main(argv: list[str]) -> int:
    a = argparse.ArgumentParser(prog="fitme.server", description=__doc__)
    a.add_argument("--root", default="fitme-data", help="data folder (default ./fitme-data)")
    a.add_argument("--host", default="0.0.0.0")
    a.add_argument("--port", type=int, default=8080)
    a.add_argument("--probe", action="store_true", help="report the runtime and exit")
    a.add_argument("--seed-gallery", action="store_true",
                   help="register catalogue builds and any built garments")
    a.add_argument("--no-queue", action="store_true",
                   help="serve without running jobs here (jobs are still accepted "
                        "for an external --jobs-only runner; Phase 6)")
    a.add_argument("--jobs-only", action="store_true",
                   help="run only the FIFO job queue (no HTTP server) and block")
    args = a.parse_args(argv[1:])

    from fitme.edna.log import log_event

    root = DataRoot(Path(args.root))
    if args.probe:
        result = probe(root.root)
        print(json.dumps(result, indent=2))
        for line in summary(result):
            print(line)
        return 0

    db = Database(root.root / "app.db")
    # Registry retire: Edna's corpus registry lives on the unified catalog
    # DB unless $EDNA_REGISTRY_DB explicitly selects legacy file mode (host
    # ingestion tooling). Migrate any legacy file's rows once, by sha256.
    if not os.environ.get("EDNA_REGISTRY_DB", "").strip():
        try:
            from fitme.edna.registry import DEFAULT_DB as _LEGACY_REGISTRY_DB
            from fitme.edna.registry import migrate_legacy_file, set_default_connection

            set_default_connection(db.conn, label=str(db.path))
            for _candidate in (os.environ.get("FITME_EDNA_REGISTRY_DB", "").strip(),
                               str(_LEGACY_REGISTRY_DB)):
                if _candidate and Path(_candidate).is_file():
                    _copied = migrate_legacy_file(_candidate, db.conn)
                    if _copied:
                        print(f"edna registry: migrated {_copied} row(s) from legacy "
                              f"{_candidate} into the unified catalog DB", flush=True)
                    break
        except Exception as _e:  # wiring must never stop the server booting
            print(f"fitme: unified registry wiring skipped ({type(_e).__name__}: {_e})",
                  flush=True)
    # Repair avatar rows registered to job folders before the canonical
    # avatars/<id> layout (their body lives in avatars/ but the row did not
    # point there — later fits then chased a missing jobs/.../body.npz).
    from fitme.server.storage import heal_avatar_folders

    healed = heal_avatar_folders(db, root.root)
    if healed:
        print(f"healed {healed} avatar folder(s) to avatars/<id>", flush=True)
    if args.seed_gallery:
        counts = seed(db, root)
        print(f"gallery: {counts['catalogue_rows']} catalogue rows, "
              f"{counts['built_rows']} built garments")
        print("now run again without --seed-gallery to start the server "
              f"(same --root: {Path(args.root).resolve()})")
        return 0

    if args.jobs_only:
        return run_jobs_only(db, root)

    if not db.gallery():                    # a fresh data folder fills itself
        from fitme.server.gallery import seed_catalogue
        n = seed_catalogue(db)
        print(f"gallery: seeded {n} catalogue rows into the fresh data folder", flush=True)

    queue = None if args.no_queue else JobQueue(db, root)
    if queue:
        queue.start()
    from fitme.server.api import App, make_server

    if os.environ.get("FITME_EDNA_SERVE_MCP", "").strip().lower() in ("1", "true", "yes"):
        # Unified backend: serve Edna's MCP tools from this process
        # (docs/architecture/unified-architecture.md) — same paths/token as Edna's
        # standalone mcp service, so existing clients just repoint.
        # NOTE: the mcp SDK imports lazily inside fitme.edna.server, so the
        # try must cover the serve call itself, not just the import — light
        # images (Dockerfile.api) lack the stack and must still boot HTTP.
        try:
            from fitme.edna.server import serve_mcp_thread

            serve_mcp_thread(
                host="0.0.0.0",
                port=int(os.environ.get("FITME_EDNA_MCP_PORT", "8766")),
                token=os.environ.get("EDNA_MCP_TOKEN", "").strip())
        except ImportError as e:
            print(f"fitme: FITME_EDNA_SERVE_MCP=1 but the MCP stack is not "
                  f"installed ({e}); install the `edna` extra to serve it",
                  flush=True)
        else:
            print("fitme: Edna MCP tools served in-process on :8766", flush=True)
            log_event("fitme-ai", "edna.mcp.serving",
                      port=int(os.environ.get("FITME_EDNA_MCP_PORT", "8766")))

    if os.environ.get("FITME_AVATAR", "").strip().lower() in ("1", "true", "yes"):
        # Merged topology: Edna's avatar WebSocket served by this
        # process against the in-process EdnaService — one backend
        # deployment for both UIs. The try must cover the serve call
        # (websockets imports + socket bind happen inside
        # serve_avatar_thread), so a light image still boots HTTP.
        # No standalone audio server here: the main handler serves
        # /audio/ from the same directory (and :8766 stays free for
        # optional MCP serving).
        try:
            from fitme.edna.avatar_server import serve_avatar_thread

            serve_avatar_thread(
                host=os.environ.get("EDNA_AVATAR_HOST", "0.0.0.0"),
                port=int(os.environ.get("EDNA_AVATAR_PORT", "8765")))
        except ImportError as e:
            print(f"fitme: FITME_AVATAR=1 but the avatar stack is not "
                  f"installed ({e}); install the `edna` extra to serve it",
                  flush=True)
        except OSError as e:
            print(f"fitme: avatar WebSocket failed to start ({e}); "
                  "continuing without it", flush=True)
        else:
            print("fitme: Edna avatar served in-process on :8765 "
                  "(UI at /avatar/, audio on this port)", flush=True)
            log_event("fitme-ai", "edna.avatar.serving",
                      port=int(os.environ.get("EDNA_AVATAR_PORT", "8765")))

    # Split-topology event bridge: when jobs execute in another process
    # (--no-queue API), tail jobs.db onto the /v1 bus so /v1/events stays
    # complete. FITME_EVENT_BRIDGE=0/1 overrides the auto default.
    bridge = None
    _bridge_env = os.environ.get("FITME_EVENT_BRIDGE", "").strip().lower()
    if _bridge_env in ("1", "true", "yes") or (_bridge_env == "" and queue is None):
        try:
            from fitme.server.eventbridge import JobsDbBridge
            from fitme.server.eventbus import get_bus

            bridge = JobsDbBridge(db.jobs_path, get_bus()).start()
            print(f"fitme: jobs.db event bridge tailing {db.jobs_path} onto /v1/events",
                  flush=True)
        except Exception as e:  # the bridge is observability; never block boot
            print(f"fitme: event bridge unavailable ({type(e).__name__}: {e})", flush=True)
            bridge = None

    server = make_server(App(db, root, queue), args.host, args.port)
    log_event("fitme-ai", "server.start", host=args.host, port=args.port)
    print(f"fitme server on http://{args.host}:{args.port} — "
          f"data in {Path(args.root).resolve()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if bridge is not None:
            bridge.stop()
        if queue:
            queue.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
