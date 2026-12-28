"""Alias for Stage 3 under the name used in the LLD (``cad_processor.py``).

The implementation lives in :mod:`pipeline.stage3_cad` and :mod:`pipeline.cad`;
this module exists so the command named in the design document works verbatim::

    python -m pipeline.cad_processor --workspace workspace/<job_id>
"""

from __future__ import annotations

from pipeline.stage3_cad import main, run

__all__ = ["main", "run"]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
