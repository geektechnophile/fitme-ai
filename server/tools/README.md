# tools — development and maintenance scripts

Two kinds of scripts live here. None of them import each other's worlds: the
fitme package is found through `SERVER` (this folder's parent), lab data
through `FITME_LAB` (default `~/lab`).

## Shop-facing helpers

* `preview.py` — front and back picture of one outfit on a typed-in person.
* `check_people.py` — build the mannequins of every size chart and report the
  measurements back (as run for `docs/guides/measurements.md`).
* `make_size_charts.py` — write `fitme/data/size_charts.json` (48 sizes).
* `make_body_regions.py` — recompute `fitme/data/skin_regions.json` from
  `skin.py` annotations.

## Development harness (copied from the sandbox lab)

These ran the wave-1 experiments: settling 141 builds, finishing them with
trims and prints, rendering review sheets, and the automated eye check. They
read settled builds from `FITME_LAB/settled` (the `fitme` package makes those
same files now, in `gallery/`).

* `settle.py`, `refresh.py`, `t_finish.py`, `tally.py` — settle builds through
  cloth simulation, re-settle those whose cut changed, finish them with trims
  and prints, and report stretch / points inside per build.
* `look.py` — the automated eye check over settled builds: skin through the
  cloth, layers through each other, holes and missing details.
* `shots.py`, `overview.py`, `parts.py`, `sheet.py` — render mannequins,
  garment parts and contact sheets for eyeballing.
* `after.py`, `where.py`, `stretch.py`, `holes.py`, `debug_*.py` — diagnostics:
  what a build's checks say after finishing, where points sit inside the skin,
  how far the cloth stretches past the cut, where holes come from.
* `bodies.py`, `t_surface.py`, `t_paint.py` — one-off generators and timing
  tests (mannequin files, cloth surface and paint timing).

`sheet.py` needs the pictures from `shots.py` first; everything with `t_` in
front is a small test, not a workflow.
