"""
patterncad.agent
================
Autonomous 2D-pattern → Front/Back technical-flat agent.

Five nodes, run as a closed loop by :mod:`patterncad.agent.pipeline`:

0. ``research``       look missing construction facts up online (cited, no
   images), cache them per garment type, and hand them to node 1.
1. ``manifest_node``  parse the pattern (sheet geometry / metadata / DXF-side
   sidecar) into the strict *Garment Feature Manifest*.
2. ``assembly``       map the manifest onto a Front & Back layer graph with
   real-world coordinates and a documented z-order.
3. ``render``         draw the layer graph as orthographic SVG flats with the
   CAD stroke hierarchy.
4. ``critic``         deterministic checklist validator against the manifest;
   defects are looped back into node 2/3 up to ``MAX_RETRIES``.
4b. ``verify``        measures the drawing back against every stated fact
   (dimensions, counts, construction, provenance) and scores its accuracy.
5. ``pipeline``       export ``flat-front-back.svg`` + ``qa-audit.json`` only
   when the checklist **and** the fact verification both clear 95 %; anything
   less is reported INCOMPLETE and writes nothing.
"""
from . import research, verify                        # noqa: F401
from .pipeline import (run, render_view, audit, export,     # noqa: F401
                       research_only)

__all__ = ["run", "render_view", "audit", "export", "research_only",
           "research", "verify"]
