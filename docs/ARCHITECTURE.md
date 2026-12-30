# Architecture

Five agents, one model, one console. This note is the map; the depth is in
[`backend/README.md`](../backend/README.md).

```
            ┌────────────────────────── patterns/ (the console) ─────────────────────────┐
            │  icons only · four pictogram steps · turntable · copy log · create again    │
            └──────────────────────────────────┬─────────────────────────────────────────┘
                                               │ POST /api/jobs · poll /api/jobs/{id}
┌──────────────────────────────────────────────▼─────────────────────────────────────────┐
│ app/main.py        catalog · capabilities · jobs · artifact files · static UI            │
│ app/jobs.py        one worker thread · bounded cache · nothing kept between runs         │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ app/agents/pipeline.py        intake → pattern → sewer → critic → publish                │
│   intake.py    request → Brief (prompt, body chart, panel budget)                        │
│   pattern.py   stage 1 + spec validator + retry with the rejection as a hint             │
│   sewer.py     stage 2 + mesh validator + retry                                          │
│   critic.py    renders the sheet and the turntable, grades 0–100, pass/review/fail       │
│   publisher.py manifest · GLB · ZIP · run.log                                            │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ app/engines/                                                                             │
│   swifttailor.py   the real adapter: probes checkout + weights + torch, then drives the  │
│                    upstream scripts (hydra overrides, PYTHONPATH, stage timeouts)        │
│   mock.py          deterministic stand-in, same file types, same spec schema             │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ app/render/                                                                              │
│   pattern.py   spec → marked-up pattern sheet (SVG)                                      │
│   mesh.py      OBJ → twelve ink views (SVG, painter's algorithm) + GLB + mesh metrics    │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

## Why it is shaped this way

* **The report is the blackboard.** One `JobReport` grows as the agents work;
  every stage event lands in it. The console polls that object, so progress, the
  verdict and the copyable log are the same payload — there is no second channel
  to keep in sync.
* **Agents may refuse.** Spec validity, mesh plausibility and render coverage are
  cheap to check and expensive to discover by eye. Each agent owns its own gate
  and its own retries, so a broken run fails next to the stage that broke it.
* **The model is not vendored.** SwiftTailor is a checkout with conda, CUDA,
  Warp and GarmentCode; pretending to import it would be a lie and a build
  hazard. The adapter shells out exactly as upstream documents, and the probe
  decides honestly between the real engine and the stand-in.
* **Rendering is server-side.** The console has no WebGL and should not. The mesh
  becomes twelve SVG views — front-facing triangles filled and depth-sorted,
  contour and fold lines drawn between them — so the turntable weighs kilobytes
  and looks like the rest of the console.
* **Nothing is kept.** Job directories are ephemeral; the cache exists so asking
  for the same garment twice costs nothing while the process is alive, and it
  evicts oldest-first. The only thing that survives runs is the icon plates.
