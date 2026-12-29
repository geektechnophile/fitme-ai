"""Component 2 - the drafter: ``spec.json`` + body measurements -> matched panels.

Its one job: turn validated selectors into **net** (stitch-line) panels whose paired
seam lengths agree, and emit the seam contract. It does not read images, does not run
a model, and does not touch DXF: allowances, notches and grainlines belong to
:mod:`pattern.cad`.

Why not GarmentCode/PyGarment or Seamly2D here: those compile a parametric garment DSL
into meshes / an XML document and then flatten. This drafter solves the same problem
the other way round - every edge is an analytic curve (line or cubic) whose length is
computed by Gauss-Legendre quadrature, so a seam pair can be *matched to 1e-11* before
anything is rasterised. The interface is deliberately GarmentCode-shaped
(``spec.json`` + measurements in, ``panels.json`` + ``stitch_pairs.json`` out) so a
GarmentCode-derived drafter could be dropped in behind the same three files.
"""

from __future__ import annotations

from .blocks import Draft, SeamPair, draft
from .contracts_io import draft_from_artifact, draft_to_artifact, read_panels, write_panels
from .measure import Body, Ease, Fabric, all_avatars, body
from .panel import EdgeContinuityError, Panel
from .qa import PanelCheck, QAReport, SeamCheck, run_qa, summary_line

__all__ = [
    "Body",
    "Draft",
    "Ease",
    "EdgeContinuityError",
    "Fabric",
    "Panel",
    "PanelCheck",
    "QAReport",
    "SeamCheck",
    "SeamPair",
    "all_avatars",
    "body",
    "draft",
    "draft_from_artifact",
    "draft_to_artifact",
    "read_panels",
    "run_qa",
    "summary_line",
    "write_panels",
]
