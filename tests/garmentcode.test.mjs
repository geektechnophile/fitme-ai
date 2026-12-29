import assert from "node:assert/strict";
import { test } from "node:test";

import { draftGarmentCode, NECKLINES } from "../src/engines/garmentcode.js";
import { gcBody, gcDesign, GARMENTCODE_DESIGN, KIND_PROGRAM, patchDesign } from "../src/engines/gc-body.js";
import { draftWith, ENGINES, OFFERED_ENGINES } from "../src/engines/index.js";
import { validateCut } from "../src/agents/cutValidator.js";
import { auditPanels } from "../src/agents/patternAgent.js";
import { stitchViews } from "../src/lib/stitch.js";
import { garmentsFor, LAYERS } from "../src/data/catalog.js";

/* One garment per kind, from the catalogue itself — the same objects the app presses. */
const KINDS = new Map();
for (const layer of LAYERS) {
  for (const garment of garmentsFor("woman", layer.id)) if (!KINDS.has(garment.kind)) KINDS.set(garment.kind, garment);
}
const kinds = [...KINDS.keys()].sort();

const area = (pts) => {
  let sum = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    sum += x1 * y2 - x2 * y1;
  }
  return Math.abs(sum) / 2;
};

const bounds = (pts) => ({
  x0: Math.min(...pts.map((p) => p[0])),
  y0: Math.min(...pts.map((p) => p[1])),
  x1: Math.max(...pts.map((p) => p[0])),
  y1: Math.max(...pts.map((p) => p[1])),
});

/* ------------------------------------------------------------------- the body */

test("the body carries GarmentCode's own keys, derived the way BodyParameters does", () => {
  const body = gcBody({ bust_cm: 100, waist_cm: 84.33, hip_cm: 103.48, shoulder_cm: 36.46 });

  for (const key of [
    "height",
    "head_l",
    "bust",
    "underbust",
    "waist",
    "hips",
    "back_width",
    "waist_back_width",
    "hip_back_width",
    "neck_w",
    "shoulder_w",
    "armscye_depth",
    "arm_length",
    "wrist",
    "leg_circ",
    "crotch_hip_diff",
    "bust_points",
    "bum_points",
    "waist_line",
    "waist_over_bust_line",
    "hips_line",
    "bust_line",
    "vert_bust_line",
    "shoulder_incl",
    "hip_inclination",
    "arm_pose_angle",
  ]) {
    assert.equal(typeof body[key], "number", `${key} is missing`);
    assert.ok(Number.isFinite(body[key]), `${key} is not finite`);
  }

  /* the six derived keys, checked by their published formulas */
  assert.equal(body._waist_level, Math.round((body.height - body.head_l - body.waist_line) * 10) / 10);
  assert.equal(body._leg_length, Math.round((body._waist_level - body.hips_line) * 10) / 10);
  assert.equal(body._bust_line, Math.round(((2 / 3) * body.vert_bust_line + (1 / 3) * body.bust_line) * 10) / 10);
  assert.equal(body._hip_inclination, body.hip_inclination / 2);
  assert.equal(body._armscye_depth, Math.round((body.armscye_depth + 2.5) * 10) / 10);
  assert.equal(body._base_sleeve_balance, Math.round((body.shoulder_w - 2) * 10) / 10);

  /* proportions the reference body in assets/bodies/mean_all.yaml actually has */
  assert.ok(body.back_width > body.waist_back_width, "the back is wider than the back waist");
  assert.ok(body.bust > body.underbust && body.hips > body.waist, "chest over underbust, hip over waist");
  assert.ok(body._leg_length > 40 && body._leg_length < 100, `leg length ${body._leg_length}`);
});

test("a bigger body is a bigger body: every linear parameter moves with the measurement", () => {
  const small = gcBody({ bust_cm: 84, waist_cm: 70, hip_cm: 90, shoulder_cm: 32 });
  const large = gcBody({ bust_cm: 116, waist_cm: 98, hip_cm: 122, shoulder_cm: 42 });
  for (const key of ["bust", "waist", "hips", "back_width", "neck_w", "armscye_depth", "height"]) {
    assert.ok(large[key] > small[key], `${key} did not grow: ${small[key]} → ${large[key]}`);
  }
});

/* ----------------------------------------------------------------- the design */

test("the design tree is GarmentCode's, and a patch merges at the leaves", () => {
  const patched = patchDesign(GARMENTCODE_DESIGN, { sleeve: { length: { v: 0.9 } }, meta: { upper: { v: "FittedShirt" } } });
  assert.equal(patched.sleeve.length.v, 0.9);
  assert.equal(patched.meta.upper.v, "FittedShirt");
  /* untouched siblings survive, which is what makes it a merge rather than a replace */
  assert.equal(patched.sleeve.end_width.v, GARMENTCODE_DESIGN.sleeve.end_width.v);
  assert.equal(patched.shirt.width.v, GARMENTCODE_DESIGN.shirt.width.v);
});

test("every garment class composes a program, and the design follows the measurements", () => {
  for (const kind of kinds) {
    const garment = KINDS.get(kind);
    const { program, design, parts } = gcDesign(garment);
    assert.ok(program.upper || program.bottom, `${kind} composes neither an upper nor a bottom`);
    assert.ok(parts.length >= 2, `${kind} names ${parts.length} part(s)`);
    assert.equal(design.meta.upper.v, program.upper || null);
    assert.equal(design.meta.bottom.v, program.bottom || null);
  }

  const tee = KINDS.get("tee");
  const inner = gcDesign({ ...tee, measurements: { ...tee.measurements, ease_cm: 6 } });
  const outer = gcDesign({ ...tee, measurements: { ...tee.measurements, ease_cm: 20 } });
  assert.ok(outer.design.shirt.width.v > inner.design.shirt.width.v, "more ease is a wider shirt");

  const long = gcDesign({ ...tee, measurements: { ...tee.measurements, length_cm: tee.measurements.length_cm + 40 } });
  assert.ok(long.design.shirt.length.v > inner.design.shirt.length.v, "a longer garment is a longer panel");
});

/* -------------------------------------------------------------- the necklines */

test("every published neckline runs from the centre front to the neck point and back", () => {
  for (const [name, fn] of Object.entries(NECKLINES)) {
    const pts = fn(7, 18, 95);
    assert.ok(pts.length >= 4, `${name} sampled ${pts.length} points`);
    const start = pts[0];
    const end = pts[pts.length - 1];
    assert.ok(Math.abs(start[0]) < 0.01 && Math.abs(start[1]) < 0.01, `${name} does not start at the centre front`);
    assert.ok(Math.abs(end[0] - 9) < 0.01 && Math.abs(end[1] + 7) < 0.01, `${name} ends at ${end.join(",")}`);
    const ys = pts.map((p) => p[1]);
    assert.ok(Math.min(...ys) >= -7.01, `${name} dips past its stated depth: ${Math.min(...ys)}`);
    assert.ok(pts.every(([x, y]) => Number.isFinite(x) && Number.isFinite(y)), `${name} has a non-finite point`);
  }
});

/* ------------------------------------------------------------------- the draft */

test("GarmentCode drafts every garment class, and every piece is a cut", () => {
  for (const kind of kinds) {
    const garment = KINDS.get(kind);
    const draft = draftGarmentCode(garment);

    assert.ok(draft.panels.length >= 2, `${kind}: ${draft.panels.length} pieces`);
    for (const panel of draft.panels) {
      const b = bounds(panel.pts);
      assert.ok(panel.pts.length >= 6, `${kind}/${panel.name}: ${panel.pts.length} points`);
      assert.ok(panel.pts.every(([x, y]) => Number.isFinite(x) && Number.isFinite(y)), `${kind}/${panel.name}: non-finite`);
      assert.ok(Math.abs(b.x0) < 400 && Math.abs(b.y1) < 400, `${kind}/${panel.name}: runaway coordinate`);
      assert.ok(area(panel.pts) >= 8, `${kind}/${panel.name}: ${area(panel.pts).toFixed(1)} cm² is a sliver`);
      assert.ok(Number.isInteger(panel.count) && panel.count >= 1, `${kind}/${panel.name}: count ${panel.count}`);
      assert.ok(panel.saCm >= 0.5 && panel.saCm <= 3, `${kind}/${panel.name}: allowance ${panel.saCm}`);
      for (const dart of panel.darts) {
        for (const key of ["apex", "a", "b"]) {
          const [x, y] = dart[key];
          assert.ok(x >= b.x0 - 0.6 && x <= b.x1 + 0.6 && y >= b.y0 - 0.6 && y <= b.y1 + 0.6, `${kind}/${panel.name}: dart ${key} outside the piece`);
        }
      }
      for (const [x, y] of panel.notches) {
        assert.ok(Number.isFinite(x) && Number.isFinite(y), `${kind}/${panel.name}: notch not a number`);
      }
    }

    /* the sheet has to be released, not merely drawn */
    const cut = validateCut(draft.panels, garment);
    assert.ok(cut.pass, `${kind}: validator ${cut.findings.filter((f) => f.severity === "error").map((f) => f.id)}`);
    const audit = auditPanels(draft.panels, garment);
    assert.ok(audit.pass, `${kind}: audit ${audit.failures.map((f) => f.id)}`);

    /* and it has to name what drafted it, which the pattern check holds every source to */
    assert.match(draft.stats.design, /^garmentcode:/, `${kind}: stats.design is "${draft.stats.design}"`);
    assert.match(draft.meta.stamp, /garmentcode/);
  }
});

test("the draft is deterministic, parametric, and says which port it is", () => {
  const garment = KINDS.get("dress");
  const once = draftGarmentCode(garment);
  const twice = draftGarmentCode(garment);
  assert.equal(once.detail.fingerprint, twice.detail.fingerprint, "the same body must draw the same dress");

  const moved = draftGarmentCode({
    ...garment,
    measurements: { ...garment.measurements, bust_cm: garment.measurements.bust_cm + 8, length_cm: garment.measurements.length_cm + 10 },
  });
  assert.notEqual(once.detail.fingerprint, moved.detail.fingerprint, "a different body must draw a different dress");

  const trace = once.trace.join("\n");
  assert.match(trace, /GarmentCode \(MIT/);
  assert.match(trace, /cannot run in a browser/);
  assert.match(trace, /darts are drawn rather than cut out/);
});

test("the fitted classes carry their darts; the relaxed ones do not pretend to", () => {
  const darts = (kind) => draftGarmentCode(KINDS.get(kind)).panels.reduce((n, p) => n + p.darts.length, 0);
  assert.ok(darts("shirt") >= 2, `a fitted shirt has ${darts("shirt")} darts`);
  assert.ok(darts("dress") >= 2, `a fitted bodice has ${darts("dress")} darts`);
  assert.equal(darts("tee"), 0, "a tee is cut without darts");
  assert.ok(darts("trousers") >= 1, "trousers take a waist dart");
});

/* -------------------------------------------------------------- the two views */

test("every GarmentCode draft sews a front and a back, in one shared frame", () => {
  for (const kind of kinds) {
    const draft = draftGarmentCode(KINDS.get(kind));
    const views = stitchViews(draft.panels, { kind });
    assert.ok(views.front, `${kind}: no front view`);
    assert.ok(views.back, `${kind}: no back view`);
    const [vx, vy, vw, vh] = String(views.viewBox).split(" ").map(Number);
    assert.ok([vx, vy, vw, vh].every(Number.isFinite) && vw > 0 && vh > 0, `${kind}: viewBox ${views.viewBox}`);
    for (const side of ["front", "back"]) {
      const [x, y, w, h] = views[side].viewBox.split(" ").map(Number);
      assert.ok(x >= vx - 0.01 && y >= vy - 0.01 && x + w <= vx + vw + 0.01 && y + h <= vy + vh + 0.01, `${kind}/${side} sits outside the shared frame`);
      assert.ok(views[side].paths.length >= 1, `${kind}/${side}: no shapes`);
    }
  }
});

test("a cape is one whole panel per view, not a mirrored half", () => {
  const draft = draftGarmentCode(KINDS.get("cape"));
  const views = stitchViews(draft.panels, { kind: "cape" });
  assert.equal(views.front.paths.length, 1, `the cape front is ${views.front.paths.length} shapes`);
  assert.equal(views.back.paths.length, 1, `the cape back is ${views.back.paths.length} shapes`);
  assert.ok(!views.front.paths[0].mirrored, "the cape front must not be a mirrored half");
});

/* --------------------------------------------------------------- the registry */

test("the engine is registered, offered, and drafts through the studio's door", async () => {
  const engine = ENGINES.find((e) => e.id === "garmentcode");
  assert.ok(engine, "garmentcode is not in ENGINES");
  assert.equal(engine.code, "GC-JS");
  assert.ok(OFFERED_ENGINES.includes("garmentcode"), "garmentcode is not offered in the picker");

  const garment = KINDS.get("tee");
  const viaRegistry = await draftWith("garmentcode", garment);
  const direct = draftGarmentCode(garment);
  assert.equal(viaRegistry.panels.length, direct.panels.length);
  assert.equal(viaRegistry.stats.design, direct.stats.design);
  assert.ok(viaRegistry.panels.every((p, i) => p.code === String.fromCharCode(65 + i)), "piece codes are not A, B, C…");
});

test("the twelve classes are the twelve the catalogue has", () => {
  assert.deepEqual(Object.keys(KIND_PROGRAM).sort(), kinds, "a garment class has no GarmentCode program");
});
