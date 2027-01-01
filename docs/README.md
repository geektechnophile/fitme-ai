# Documentation index

All project documents, categorized. Start with the **BRD → HLD → LLD** spine
for requirements → design → module/operation detail, then dive into the
category that matches your task. Component READMEs stay next to their code
(`avatar-ui/README.md`, `avatar-ui/upgrade/README.md`, `server/tools/README.md`,
`server/fitme/pattern_first/README.md`) — they are part of those packages,
not this tree.

| Folder | What lives there |
|---|---|
| [brd/](brd/BRD.md) | `BRD.md` — business requirements as built (FR-01…12, NFR-01…06, limits, acceptance) |
| [hld/](hld/HLD.md) | `HLD.md` — system design: topologies, components, stores, decisions, interfaces |
| [lld/](lld/LLD.md) | `LLD.md` — module design, schemas, agent/graph internals, and complete operation flows F1–F10 |
| [architecture/](architecture/unified-architecture.md) | `unified-architecture.md` — the Phases 1–4 unification record (gateway, graph, memory, auth, bridge, workspace) with its remaining-work list |
| [operations/](operations/complete-reference.md) | `complete-reference.md` — every route/process/config/storage surface; `runbook.md` — install-day ops, backups, sign-off checklist, troubleshooting |
| [guides/](guides/INSTALL.md) | `INSTALL.md` — bare-metal + Android install/run; `measurements.md` — what every size means and how to take it |
| [quality/](quality/autonomous_garment_quality_plan.md) | `autonomous_garment_quality_plan.md` + `pattern_accuracy_gate.md` + `dress_accuracy.md` — five-gate garment-quality requirements (gates explicitly not passed); `pattern-lab.md` — the quarantined experimentation boundary |
| [specs/](specs/ramp_walk_spec.md) | `ramp_walk_spec.md` — owner's ramp-walk categories/stage spec (source text also stored in asset descriptions) |
| [references/](references/rampwalk_reference_analysis.md) | Evidence/audit notes for user-supplied reference assets: `rampwalk_reference_analysis.md` (behind `fitme/body/reference.py` + `data/reference_walks/`), `pink_dress_reference.md`, `clo3d_project_inventory.md`, `clo3d_motion_references.md`, `sleeve_reference_inspection.md`, `tshirt_drive_reference.md`, `public_garment_research.md` |
| [examples/](examples/pattern-first-foundation/README.md) | Pattern-first synthetic verification fixtures (input/validation/SVG/DXF) |
| [images/](images/sample-avatars.jpg) | `sample-avatars.jpg` — README hero image |

Root: [`../README.md`](../README.md) is the project front page (quick start,
pages/layout, how to build/test). Live-doc rule: code is the source of truth —
when behaviour changes, update the BRD/HLD/LLD spine and the affected
category doc in the same change.
