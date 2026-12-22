"""Video intake: a 360° phone capture in, a fitted avatar out.

The mobile app sends one MP4/MOV of the shopper turning once, their height, and the
body base. Stage 1 checks the capture and either rejects it with words that say what to
redo, or Stage 2 pulls the four silhouette views (front, 45°, side, rear) and fits the
Anny body to them, locked to the supplied height. Memory is checked at every stage exit
(Slots 1 and 2 must leave nothing behind).

Run `python -m fitme.video capture.json --out folder`.
"""

from __future__ import annotations

SCHEMA = "1.0"
VIEWS = (0, 45, 90, 180)  # degrees: front, three-quarter, side profile, rear
