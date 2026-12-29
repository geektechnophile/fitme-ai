/**
 * SewFormer — the spec, the parameters, and the fourth source in the picker.
 *
 * The interesting assertions are not "it produced panels": they are that the format is read the way
 * the format means (a relative curvature bows an edge, an additive parameter moves only the edges
 * the template names, a range is respected and reported), that a scribbled spec is rejected rather
 * than half-drawn, and that the whole thing lands in the same panel model as the other three
 * sources — because that is what makes it a fourth *source* rather than a fourth drawing.
 */

import assert from "node:assert/strict";
import test from "node:test";

import { applyParameters, controlPoint, decodePanel, decodeSpec, quad } from "../src/engines/sw-spec.js";
import { KIND_TEMPLATE, TEMPLATES, templateFor } from "../src/engines/sw-templates.js";
import { SF_TEMPLATES, draftSewformer, sfParameters } from "../src/engines/sewformer.js";
import { ENGINES, OFFERED_ENGINES, draftWith, resetDraftMemory } from "../src/engines/index.js";
import { validateCut } from "../src/agents/cutValidator.js";
import { auditPanels } from "../src/agents/patternAgent.js";
import { stitchViews } from "../src/lib/stitch.js";

const BODY = {
  bust_cm: 98,
  waist_cm: 82,
  hip_cm: 102,
  length_cm: 70,
  sleeve_cm: 22,
  shoulder_cm: 43,
  hem_cm: 104,
  ease_cm: 6,
  sa_cm: 1,
};

const garment = (kind, measurements = BODY) => ({
  id: `${kind}-test`,
  name: `${kind} test`,
  kind,
  measurements: { ...measurements },
});

/** A four-vertex sleeve, written by hand in the upstream format: one curved edge, one straight. */
const SLEEVE_SPEC = {
  pattern: {
    panels: {
      sleeve: {
        translation: [0, 0, 0],
        vertices: [
          [-10, 0],
          [10, 0],
          [12, 15],
          [-12, 15],
        ],
        edges: [
          { endpoints: [0, 1] },
          { endpoints: [1, 2] },
          { endpoints: [2, 3], curvature: [0.5, 0.5] },
          { endpoints: [3, 0] },
        ],
      },
      body: {
        translation: [0, 0, -9],
        vertices: [
          [0, 0],
          [24, 0],
          [24, 40],
          [0, 40],
        ],
        edges: [
          { endpoints: [0, 1] },
          { endpoints: [1, 2] },
          { endpoints: [2, 3] },
          { endpoints: [3, 0] },
        ],
      },
    },
    stitches: [
      [
        { panel: "sleeve", edge: 2 },
        { panel: "body", edge: 1 },
      ],
    ],
  },
  properties: { curvature_coords: "relative", units_in_meter: 100 },
  parameters: {
    sllength: {
      type: "additive_length",
      value: 0,
      range: [-12, 34],
      influence: [
        {
          panel: "sleeve",
          edge_list: [
            { id: 1, direction: "start", along: [0, -1] },
            { id: 3, direction: "end", along: [0, -1] },
          ],
        },
      ],
    },
  },
  parameter_order: ["sllength"],
};

/* ------------------------------------------------------------------ the format */

test("a relative control point sits along the edge and across it, both in edge-lengths", () => {
  /* a horizontal edge 20 cm long, from (-10, 0) to (10, 0): half way along is the origin */
  const mid = controlPoint([-10, 0], [10, 0], [0.5, 0]);
  assert.ok(Math.abs(mid[0] - 0) < 1e-9 && Math.abs(mid[1]) < 1e-9, JSON.stringify(mid));

  /* a quarter of the edge length across it is 5 cm, on one side or the other */
  const across = controlPoint([-10, 0], [10, 0], [0.5, 0.25]);
  assert.ok(Math.abs(Math.abs(across[1]) - 5) < 1e-9, JSON.stringify(across));

  /* and the same curvature on a twice-as-long edge bows twice as far: it is relative, not absolute */
  const long = controlPoint([-20, 0], [20, 0], [0.5, 0.25]);
  assert.ok(Math.abs(Math.abs(long[1]) - 10) < 1e-9, JSON.stringify(long));

  /* the quadratic that results passes through the midpoint between the chord and its apex */
  const curve = quad([-10, 0], controlPoint([-10, 0], [10, 0], [0.5, 0.25]), [10, 0], 8);
  assert.equal(curve.length, 9);
  const apex = curve[4];
  assert.ok(Math.abs(apex[1]) > 1, "a bowed edge must leave the chord");
});

test("a panel decodes into a closed outline, its curve sampled rather than its corner cut", () => {
  const panel = decodePanel("sleeve", SLEEVE_SPEC.pattern.panels.sleeve);
  const straight = decodePanel("body", SLEEVE_SPEC.pattern.panels.body);

  assert.ok(panel.pts.length > 4, `a four-edge panel with one curve needs more than four points (${panel.pts.length})`);
  assert.ok(panel.pts.length > straight.pts.length, "the curved panel must carry more points than the square one");
  assert.equal(panel.curved, 1);
  assert.equal(straight.curved, 0);
  assert.equal(straight.pts.length, 4, "a panel with no curvature is its own vertices");

  /* closed: the first and last points are not the same point, but the loop is */
  const [x0, y0] = panel.pts[0];
  const [x1, y1] = panel.pts[panel.pts.length - 1];
  assert.ok(Math.hypot(x1 - x0, y1 - y0) > 0.01, "the decoder must not repeat the closing point");

  /* the sampled curve leaves the chord by roughly the curvature's own bow */
  const apex = panel.pts.reduce((best, p) => (Math.abs(p[1]) > Math.abs(best[1]) ? p : best), panel.pts[0]);
  assert.ok(Math.abs(apex[1]) > 17, `the cap should rise above the 15 cm shoulder line (apex y ${apex[1]})`);
});

test("a spec that does not hold together is refused, with the reason", () => {
  assert.throws(() => decodeSpec({}), /no pattern\.panels/);
  assert.throws(() => decodeSpec({ pattern: { panels: { a: { vertices: [[0, 0]], edges: [] } } } }), /not a closed loop/);
  assert.throws(
    () =>
      decodeSpec({
        pattern: {
          panels: { a: { vertices: [[0, 0], [1, 0], [1, 1]], edges: [{ endpoints: [0, 1] }, { endpoints: [1, 2] }, { endpoints: [2, 9] }] } },
        },
      }),
    /vertex that does not exist/,
  );
  assert.throws(
    () => decodeSpec({ pattern: { panels: SLEEVE_SPEC.pattern.panels, stitches: [[{ panel: "nope", edge: 0 }, { panel: "sleeve", edge: 0 }]] } }),
    /does not have/,
  );
  assert.throws(
    () => decodeSpec({ pattern: { panels: SLEEVE_SPEC.pattern.panels, stitches: [[{ panel: "sleeve", edge: 9 }, { panel: "body", edge: 0 }]] } }),
    /has 4/,
  );
});

test("an additive parameter moves the edge ends the template names, and only those", () => {
  const before = decodePanel("sleeve", SLEEVE_SPEC.pattern.panels.sleeve);
  const { spec } = applyParameters(SLEEVE_SPEC, { sllength: 8 });
  const after = decodeSpec(spec).panels.find((p) => p.name === "sleeve");

  const height = (panel) => Math.max(...panel.pts.map(([, y]) => y)) - Math.min(...panel.pts.map(([, y]) => y));
  assert.ok(Math.abs(height(after) - (height(before) + 8)) < 0.6, `${height(before)} → ${height(after)} for +8 cm`);

  /* the cap is not an influenced edge: its curvature is untouched */
  assert.deepEqual(spec.pattern.panels.sleeve.edges[2].curvature, [0.5, 0.5]);
  /* and the panel the parameter does not name is untouched */
  assert.deepEqual(spec.pattern.panels.body.vertices, SLEEVE_SPEC.pattern.panels.body.vertices);
});

test("a value outside a parameter's range is clamped, and the clamp is reported", () => {
  const { spec, clamped } = applyParameters(SLEEVE_SPEC, { sllength: 400 });
  assert.equal(spec.parameters.sllength.value, 34);
  assert.equal(clamped.length, 1);
  assert.equal(clamped[0].name, "sllength");
  assert.equal(clamped[0].asked, 400);
  assert.equal(clamped[0].used, 34);

  const inside = applyParameters(SLEEVE_SPEC, { sllength: 8 });
  assert.deepEqual(inside.clamped, []);
});

/* ----------------------------------------------------------------- the templates */

test("every template is a spec the decoder accepts, and every kind has one", () => {
  const kinds = ["tee", "shirt", "dress", "skirt", "trousers", "shorts", "jumpsuit", "hoodie", "vest", "coat", "robe", "cape"];
  for (const kind of kinds) {
    assert.ok(KIND_TEMPLATE[kind], `${kind} has no template`);
    assert.ok(TEMPLATES[KIND_TEMPLATE[kind]], `${kind} points at a template that does not exist`);
  }

  for (const [name, template] of Object.entries(SF_TEMPLATES)) {
    const decoded = decodeSpec(template.spec);
    assert.ok(decoded.panels.length >= 2, `${name} has ${decoded.panels.length} panels`);
    assert.ok(decoded.stitches.length >= 2, `${name} records ${decoded.stitches.length} stitch pairs`);
    for (const panel of decoded.panels) {
      assert.ok(panel.pts.length >= 4, `${name}/${panel.name} has ${panel.pts.length} points`);
      const ys = panel.pts.map(([, y]) => y);
      const xs = panel.pts.map(([x]) => x);
      assert.ok(Math.max(...xs) - Math.min(...xs) > 2, `${name}/${panel.name} is a hairline`);
      assert.ok(Math.max(...ys) - Math.min(...ys) > 2, `${name}/${panel.name} is flat`);
    }
    /* a template's parameters must all be declared, and in a known type */
    for (const parameter of Object.values(template.spec.parameters)) {
      assert.ok(["length", "additive_length", "curve"].includes(parameter.type), `unknown type ${parameter.type}`);
      assert.ok(Array.isArray(parameter.range) && parameter.range.length === 2);
      assert.ok(parameter.influence.length > 0, "a parameter that influences nothing is not a parameter");
    }
    for (const name2 of template.spec.parameter_order) {
      assert.ok(template.spec.parameters[name2], `${template.name} orders "${name2}", which it does not define`);
    }
  }
});

test("a mirrored pair is drafted as one construction, so both halves move together", () => {
  /* both front halves of a coat are the same pattern, mirrored: widening the body must widen both,
   * or the two halves of the same garment would be cut to different widths */
  const template = templateFor("coat");
  const values = sfParameters(garment("coat", { ...BODY, bust_cm: 130 }), template);
  const { spec } = applyParameters(template.spec, values);

  const width = (name) => {
    const panel = spec.pattern.panels[name];
    const xs = panel.vertices.map(([x]) => x);
    return Math.max(...xs) - Math.min(...xs);
  };
  assert.ok(Math.abs(width("front_left") - width("front_right")) < 0.05, `${width("front_left")} vs ${width("front_right")}`);
  /* a 130 cm bust, cut as a front half, is a little over 34 cm at the hem */
  assert.ok(width("front_left") > 34, `a 130 cm bust should widen the coat (got ${width("front_left")})`);
});

/* ---------------------------------------------------------------- the engine */

test("every garment kind drafts, validates, audits and sews two different views", () => {
  for (const kind of Object.keys(KIND_TEMPLATE)) {
    const g = garment(kind);
    const draft = draftSewformer(g);

    assert.ok(draft.panels.length >= 2, `${kind}: ${draft.panels.length} panels`);
    assert.equal(draft.panels.every((p) => p.pts.length >= 4), true, `${kind}: a panel has too few points`);
    assert.equal(draft.panels.every((p) => Number.isFinite(p.count) && p.count >= 1), true, `${kind}: cut counts`);
    assert.deepEqual(
      draft.panels.map((p) => p.code),
      draft.panels.map((_, i) => String.fromCharCode(65 + i)),
      `${kind}: piece codes are not in order`,
    );

    const verdict = validateCut(draft.panels, g);
    assert.equal(verdict.valid !== false && !verdict.errors?.length, true, `${kind}: validator rejected ${JSON.stringify(verdict.errors)}`);
    const audit = auditPanels(draft.panels, g);
    assert.equal(audit.ok !== false && !audit.flags?.length && !audit.issues?.length, true, `${kind}: audit flagged ${JSON.stringify(audit.flags || audit.issues)}`);

    const views = stitchViews(draft.panels, { kind });
    assert.ok(views.front && views.back, `${kind}: one of the two views is missing`);
    assert.ok(views.front.paths.length >= 2 && views.back.paths.length >= 2, `${kind}: a view is empty`);
    assert.notEqual(
      views.front.paths.map((p) => p.d).join("|"),
      views.back.paths.map((p) => p.d).join("|"),
      `${kind}: the front and back views are the same drawing`,
    );
  }
});

test("a sleeveless garment drafts without sleeves, and its stitch list survives the loss", () => {
  const vest = draftSewformer(garment("vest"));
  assert.equal(vest.panels.some((p) => /sleeve/i.test(p.name)), false, "a vest must not cut a sleeve");
  assert.equal(vest.panels.length, 2, `${vest.panels.length} panels`);
  assert.ok(vest.stats.stitches >= 2);
});

test("the draft answers its own measurements, and repeats itself exactly", () => {
  const narrow = draftSewformer(garment("tee", { ...BODY, bust_cm: 84 }));
  const wide = draftSewformer(garment("tee", { ...BODY, bust_cm: 124 }));
  const again = draftSewformer(garment("tee", { ...BODY, bust_cm: 84 }));

  const bbox = (draft) => {
    const panel = draft.panels.find((p) => p.name === "front");
    const xs = panel.pts.map(([x]) => x);
    return Math.max(...xs) - Math.min(...xs);
  };
  assert.ok(bbox(wide) > bbox(narrow) + 2, `124 cm bust ${bbox(wide)} vs 84 cm ${bbox(narrow)}`);
  assert.equal(again.detail.fingerprint, narrow.detail.fingerprint, "the same garment must draft the same geometry");

  /* length is an addition to the hem, not a multiplier on the whole panel */
  const long = draftSewformer(garment("tee", { ...BODY, length_cm: 96 }));
  const short = draftSewformer(garment("tee", { ...BODY, length_cm: 44 }));
  const height = (draft) => {
    const panel = draft.panels.find((p) => p.name === "front");
    return Math.max(...panel.pts.map(([, y]) => y));
  };
  assert.ok(height(long) > height(short) + 20, `${height(long)} vs ${height(short)}`);
});

test("the parameters a body produces stay inside the template's own ranges", () => {
  const extremes = [
    { bust_cm: 40, waist_cm: 34, hip_cm: 44, length_cm: 24, sleeve_cm: 4, hem_cm: 40, ease_cm: 0, sa_cm: 1 },
    { bust_cm: 160, waist_cm: 150, hip_cm: 168, length_cm: 165, sleeve_cm: 70, hem_cm: 200, ease_cm: 20, sa_cm: 2 },
  ];
  for (const kind of Object.keys(KIND_TEMPLATE)) {
    for (const measurements of extremes) {
      const template = templateFor(kind);
      const values = sfParameters(garment(kind, measurements), template);
      for (const [name, value] of Object.entries(values)) {
        const [lo, hi] = template.spec.parameters[name].range;
        assert.ok(value >= lo - 1e-9 && value <= hi + 1e-9, `${kind}/${name} = ${value} outside [${lo}, ${hi}]`);
      }
      /* an extreme body must still draft rather than throw */
      assert.ok(draftSewformer(garment(kind, measurements)).panels.length >= 2, `${kind} at the extremes`);
    }
  }
});

test("the trace says what ran and what could not", () => {
  const draft = draftSewformer(garment("coat"));
  const trace = draft.trace.join("\n");
  assert.match(trace, /SewFormer/);
  assert.match(trace, /no licence published/);
  assert.match(trace, /PyTorch/);
  assert.match(trace, /template/);
  assert.match(trace, /parameters:/);
  assert.match(trace, /curvature relative/);
  assert.ok(draft.stats.stitches > 0);
  assert.match(draft.meta.stamp, /sewformer/);
});

test("the registry offers a fourth source that drafts through draftWith", async () => {
  resetDraftMemory();
  const engine = ENGINES.find((e) => e.id === "sewformer");
  assert.ok(engine, "sewformer is not in the registry");
  assert.equal(engine.code, "SF-2D");
  assert.ok(OFFERED_ENGINES.includes("sewformer"), "sewformer is not offered in the picker");
  assert.equal(OFFERED_ENGINES.length, 4);

  const lines = [];
  const first = await draftWith("sewformer", garment("dress"), { log: (message) => lines.push(message) });
  assert.equal(first.engineId, "sewformer");
  assert.equal(first.verdict, "first");
  assert.ok(first.panels.length >= 4);
  assert.ok(lines.some((line) => /SF-2D/.test(line)), "the log must name the source");

  const repeat = await draftWith("sewformer", garment("dress"));
  assert.equal(repeat.verdict, "repeat");
  assert.equal(repeat.fingerprint, first.fingerprint);

  const moved = await draftWith("sewformer", garment("dress", { ...BODY, waist_cm: 94, hip_cm: 110 }));
  assert.equal(moved.verdict, "dynamic");
  assert.notEqual(moved.fingerprint, first.fingerprint);
});
