import assert from "node:assert/strict";
import { test } from "node:test";
import { roleOf, stitchViews } from "../src/lib/stitch.js";

/* A panel is a name, an outline, and what the engine said about cutting it. */
const panel = (name, w, h, extra = {}) => ({
  name,
  pts: [
    [0, 0],
    [w, 0],
    [w, h],
    [0, h],
  ],
  count: 1,
  onFold: false,
  ...extra,
});

/** A half: straight centre edge, slanted side seam — i.e. not its own mirror image. */
const half = (name, w, h, extra = {}) => ({
  name,
  pts: [
    [0, 0],
    [w, 0],
    [w * 0.8, h],
    [0, h],
  ],
  count: 2,
  onFold: false,
  ...extra,
});

const bbox = (view) => {
  const xs = view.paths.flatMap((p) => p.d.slice(1, -1).split("L").map((pair) => Number(pair.split(" ")[0])));
  return { min: Math.min(...xs), max: Math.max(...xs), width: Math.max(...xs) - Math.min(...xs) };
};

test("a panel is recognised by the name its engine gave it", () => {
  assert.equal(roleOf("simon.frontRight"), "front");
  /* a skirt half is a body panel for the view it belongs to: `skirt_back` is the *back* of a
   * skirt, not a nameless "skirt" — else the back view of a dress loses its skirt */
  assert.equal(roleOf("skirt_back"), "back");
  assert.equal(roleOf("skirt_front"), "front");
  assert.equal(roleOf("pant_back"), "back");
  assert.equal(roleOf("carlton.back"), "back");
  assert.equal(roleOf("carlton.tail"), "back");
  assert.equal(roleOf("huey.sleeve"), "sleeve");
  assert.equal(roleOf("carlton.undersleeve"), "under-sleeve");
  assert.equal(roleOf("simon.collar"), "collar");
  assert.equal(roleOf("simon.collarStand"), "collar-stand");
  assert.equal(roleOf("huey.hood"), "hood");
  assert.equal(roleOf("sandy.waistband"), "band");
  assert.equal(roleOf("simon.yoke"), "yoke");
  assert.equal(roleOf("sandy.skirt"), "skirt");
  // facings, pockets and welts are not the silhouette
  assert.equal(roleOf("carlton.frontFacing"), "detail");
  assert.equal(roleOf("carlton.pocketFlap"), "detail");
  assert.equal(roleOf("simon.cuff"), "detail");
});

test("a panel cut twice is a half: one copy, mirrored about the centre line", () => {
  const { front } = stitchViews([panel("teagan.front", 30, 80, { count: 2 })], { kind: "tee" });
  const body = front.paths.filter((p) => p.role === "front");
  assert.equal(body.length, 2);
  assert.equal(body.filter((p) => p.mirrored).length, 1, "exactly one half is the mirror");
  const box = bbox(front);
  assert.equal(box.width, 60, "the two halves make one body");
  assert.equal(Math.round(box.min), -30);
  assert.equal(Math.round(box.max), 30);
});

test("a piece laid on the fold keeps a fold line in front and closes at centre back", () => {
  const panels = [panel("sandy.skirt", 48, 60, { onFold: true })];
  const { front, back } = stitchViews(panels, { kind: "skirt" });
  assert.ok(front.folds.length >= 1, "the front of a fold-cut piece has a fold line");
  assert.equal(front.seams.length, 0, "and no seam down the middle");
  assert.ok(back.seams.length >= 1, "the same piece drawn as the back closes");
  assert.equal(back.folds.length, 0);
});

test("front and back are drawn in one frame, so a narrow back is not blown up", () => {
  const panels = [panel("huey.front", 29, 78, { count: 2 }), panel("huey.back", 29, 78, { onFold: true })];
  const views = stitchViews(panels, { kind: "hoodie" });
  assert.equal(views.front.viewBox, views.back.viewBox);
  assert.equal(views.viewBox, views.front.viewBox);
});

test("an extension piece stacks under its neighbour instead of standing beside it", () => {
  const panels = [panel("carlton.back", 34, 40, { count: 2 }), panel("carlton.tail", 40, 70, { count: 2 })];
  const { back } = stitchViews(panels, { kind: "coat" });
  const ys = back.paths
    .flatMap((p) => p.d.slice(1, -1).split("L").map((pair) => Number(pair.split(" ")[1])));
  const height = Math.max(...ys) - Math.min(...ys);
  assert.ok(height > 100, `a tailcoat back is back + tail, not one of them (got ${Math.round(height)})`);
  const horizontal = back.seams
    .map((seam) => seam.match(/^M(-?[\d.]+) (-?[\d.]+)L(-?[\d.]+) (-?[\d.]+)$/))
    .filter(Boolean)
    .some(([, , y1, , y2]) => y1 === y2);
  assert.ok(horizontal, "a waist seam joins the two pieces");
});

test("a facing strip the engine named like a back is dropped", () => {
  const panels = [panel("cape.back", 38, 42, { count: 2 }), panel("cape.backEdge", 4, 60, { count: 2 })];
  const { back } = stitchViews(panels, { kind: "cape" });
  const box = bbox(back);
  assert.ok(box.width > 60, "the wide back panel is the garment");
  assert.equal(back.paths.filter((p) => p.role === "back").length, 2, "one panel, mirrored — not two");
});

test("a frontRight and a frontLeft stand side by side on the centre seam", () => {
  const panels = [
    { name: "simon.frontRight", pts: [[0, 0], [20, 0], [18, 40], [0, 40]], count: 1, onFold: false },
    { name: "simon.frontLeft", pts: [[0, 0], [22, 0], [22, 40], [2, 40]], count: 1, onFold: false },
  ];
  const { front } = stitchViews(panels, { kind: "shirt" });
  const body = front.paths.filter((p) => p.role === "front");
  assert.equal(body.length, 2, "each half is drawn once, as drafted");
  assert.equal(body.filter((p) => p.mirrored).length, 0, "neither is mirrored: they are the two halves");
  const box = bbox(front);
  assert.equal(Math.round(box.width), 42, "and they meet at x = 0 without overlapping");
  assert.equal(Math.round(box.min), -20);
});

test("sleeves hang outboard, one mirrored from the other", () => {
  const panels = [panel("teagan.front", 30, 80, { count: 2 }), panel("teagan.sleeve", 20, 40, { count: 2 })];
  const { front } = stitchViews(panels, { kind: "tee" });
  const sleeves = front.paths.filter((p) => p.role === "sleeve");
  assert.equal(sleeves.length, 2);
  assert.equal(sleeves.filter((p) => p.mirrored).length, 1);
  const xs = sleeves.flatMap((p) => p.d.slice(1, -1).split("L").map((pair) => Number(pair.split(" ")[0])));
  assert.ok(Math.abs(Math.min(...xs) + Math.max(...xs)) < 1, "the pair is symmetric about the centre line");
});

test("a draft with no body panel sews up into nothing, rather than into a guess", () => {
  const views = stitchViews([panel("huey.pocket", 20, 20), panel("huey.cuff", 10, 6)], { kind: "tee" });
  assert.equal(views.front, null);
  assert.equal(views.back, null);
  assert.equal(views.viewBox, null);
  assert.deepEqual(stitchViews([], { kind: "tee" }), { front: null, back: null, viewBox: null });
});

test("every outline is a closed, finite path", () => {
  const panels = [
    panel("teagan.front", 30, 80, { count: 2 }),
    panel("teagan.back", 30, 80, { onFold: true }),
    panel("teagan.sleeve", 20, 40, { count: 2 }),
  ];
  const { front, back } = stitchViews(panels, { kind: "tee" });
  for (const view of [front, back]) {
    assert.ok(view.paths.length > 0);
    for (const piece of view.paths) {
      assert.match(piece.d, /^M-?[\d.]+ -?[\d.]+(L-?[\d.]+ -?[\d.]+)+Z$/);
      assert.ok(piece.d.match(/-?\d+(\.\d+)?/g).every((n) => Number.isFinite(Number(n))));
    }
    for (const seam of view.seams) assert.match(seam, /^M-?[\d.]+ -?[\d.]+L-?[\d.]+ -?[\d.]+$/);
    assert.ok(view.viewBox.split(" ").map(Number).every(Number.isFinite));
    assert.ok(view.width > 0 && view.height > 0);
  }
});

test("the same panels always sew the same garment", () => {
  const panels = [panel("teagan.front", 30, 80, { count: 2 }), panel("teagan.sleeve", 20, 40, { count: 2 })];
  const once = stitchViews(panels, { kind: "tee" });
  const twice = stitchViews(panels, { kind: "tee" });
  assert.deepEqual(once, twice);
});
