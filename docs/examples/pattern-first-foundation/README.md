# Pattern-first foundation: synthetic verification only

This example contains two 100 × 200 mm **synthetic rectangles**, not a sweater,
shirt, trousers, garment block, or production pattern. It demonstrates a schema,
a seam-ratio check, and experimental file serialization. **DRAFT — PENDING
PHYSICAL SAMPLE FIT** is mandatory; these files are not approved for cutting.

| Output | Path | Bytes |
| --- | --- | ---: |
| Input | `synthetic-input.json` | 3,173 |
| Validation report | `synthetic-validation.json` | 652 |
| Approximate offset SVG | `synthetic.svg` | 1,747 |
| Layered DXF | `synthetic.dxf` | 17,744 |

Bounding boxes: A = 100 × 200 mm, B = 100 × 200 mm. Seam `join`: edge A
200 mm, edge B 200 mm, ratio A/B = 1.000, numerical graph status PASS.
PASS means the limited graph checks passed, **not** that the shapes fit or are
physically approved. SVG/DXF use approximate curve sampling and polygon buffering.

Six focused tests were run on this foundation, including SVG XML parsing,
DXF parsing and `ezdxf` audit; all passed. No actual garment or Blender fit
was tested. The registry has no implementations and live Stage 2 and fitting
remain mesh-based; the requested refactor, garment blocks, forward simulation,
remaining exporters and sweater/shirt/bottom verification are not completed.
