# Dress.abc — the reverse-engineering report (24 Dec 2026)

The owner supplied `uploads/Dress.abc` — "a female adult model ramp walk" — and asked for
it to be reverse engineered and the exact ramp walk replicated/generated for female and
male, kid, teen and adult. This is what the file contains, how it was measured, and how
the six replications were generated. The measurements live in code at
`server/fitme/body/reference.py`; the generated walks ship in
`server/fitme/data/reference_walks/`.

## What the file contains

Imported with Blender 4.5's Alembic reader and measured vertex by vertex:

| Property | Measured |
|---|---|
| Content | one mesh, `cloth_parent` — 7,935 vertices, 7,593 polygons |
| What it is | a floor-length gown with a shoulder cape, cloth-simulated over a walking body — the body itself is **not** in the file |
| Skeleton / materials / textures | none — it is a baked point cache (pure vertex animation) |
| Frames | 250 at 24 fps = 10.42 s |
| Units | millimetres; figure (hem to hood peak) 1,311 tall; waist line at 0.55 of the height |
| Route | out and back along a 4.7 m ramp: a gentle S-curve entry onto the line, straight cruise, decelerate, a 180° pivot turn on the spot, then walking back |
| Cruise speed | 1.38 m/s |
| Cadence | 111 steps/min (measured three independent ways: head-bob autocorrelation 1.85 Hz, front-hem staircase period 13 frames, hem lift cycle) |
| Phases | settle 0–1.0 s · accelerate 1.0–2.7 s · cruise 2.7–4.8 s · decelerate 4.8–6.4 s · pivot turn 6.4–9.1 s · walk back 9.1–10.42 s |
| Head bob | 31 mm = 2.4 % of stature |
| Waist sway | ±21 mm = 1.6 % of stature |
| Hem swing | ±105 mm |

## The one honest finding

The source animation overstrides: the body advances 0.57 of its stature per step — a
stylised exaggeration beyond the leg reach of a human-proportioned mannequin. Everything
else in the walk is dynamically consistent (Froude number ≈ 0.53, a natural brisk walk).

## How the six replications are exact

Each generated walk keeps, exactly:

* the **timing** — 250 frames at 24 fps, the source's own frame count and phase windows;
* the **route shape and heading** — the source's measured path and heading arrays,
  replayed frame for frame, including the S-curve entry and the full pivot turn;
* the **speed profile** — measured speed per frame; the steps shorten exactly where the
  source slows and nearly stop in the pivot;
* the **cadence anchor** — 111 steps/min for the adult female, leg-scaled for the other
  groups (kids quicker, men slower) the way real steps scale with leg length;
* the **bob and sway shares** — the measured 2.4 % / 1.6 % of stature, with each
  group's character from the owner's own eight-category spec.

Where a body cannot express the source (the exaggerated step), it takes the longest
clean step its legs allow. For the adult female that lands the cruise at 1.34 m/s
against the measured 1.38 — practically the same walk. The ramp length scales with each
group's clean stride (kids ≈ 4.0 m, adults ≈ 4.9–5.6 m) so the timing stays
frame-for-frame identical.

## What was generated

Six animated, rigged GLBs (104 bones, the animation inside, 250 frames) + preview
pictures + a measured record each, in `server/fitme/data/reference_walks/`:

| type | cadence | step | cruise | ramp |
|---|---|---|---|---|
| ref_kid_female | 130.9 spm | 0.50 m | 1.09 m/s | 3.97 m |
| ref_kid_male | 130.9 spm | 0.55 m | 1.20 m/s | 4.34 m |
| ref_teen_female | 115.2 spm | 0.71 m | 1.37 m/s | 4.96 m |
| ref_teen_male | 106.7 spm | 0.85 m | 1.52 m/s | 5.50 m |
| ref_adult_female | 110.8 spm | 0.73 m | 1.34 m/s | 4.87 m |
| ref_adult_male | 106.7 spm | 0.86 m | 1.53 m/s | 5.56 m |

The exported GLBs were verified by re-importing them and comparing the bone-driven
deformation against the reference skinning, frame by frame — centroids and heights agree
to the millimetre, and every figure walks out, pivots ~175–180°, and walks back.

In the app: Assets → Ramp walks shows the six with a "replicated from your Dress.abc"
badge and a **▶ Watch the walk (3D)** button that plays the animation; the Fit tab lets
any of them be selected as the walk for a job.
