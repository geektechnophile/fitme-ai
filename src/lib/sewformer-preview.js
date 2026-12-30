/**
 * Preview adapters for the labelled SewFormer workspace.
 *
 * These functions only turn a pattern spec into drawings. They do not run image inference,
 * drape cloth, estimate a body, or edit a mesh. The workspace labels those boundaries in the UI.
 */
import { draftSewformer } from "../engines/sewformer.js";
import { decodeSpec } from "../engines/sw-spec.js";
import { templateFor } from "../engines/sw-templates.js";
import { stitchViews } from "./stitch.js";

export const LOCAL_SEWFORMER_GARMENT = Object.freeze({
  name: "Local tee preview",
  kind: "tee",
  accent: "#a33427",
  fabric: "cotton",
  gsm: 180,
  measurements: Object.freeze({
    bust_cm: 92,
    waist_cm: 74,
    hip_cm: 95,
    length_cm: 70,
    sleeve_cm: 20,
    ease_cm: 8,
    sa_cm: 1,
  }),
});

const labelFor = (name) => String(name || "panel").replace(/[_-]+/g, " ").toUpperCase();

function viewsFor(panels, kind) {
  try {
    return stitchViews(panels, { kind });
  } catch {
    // A valid spec can use a topology the flat-view layout does not know. The pattern remains
    // useful; the workspace will say that front/back drawing is unavailable rather than inventing.
    return { front: null, back: null, viewBox: undefined };
  }
}

/** A deterministic, measurement/template-driven preview — never a photograph reconstruction. */
export function localSewformerPreview() {
  const garment = { ...LOCAL_SEWFORMER_GARMENT, measurements: { ...LOCAL_SEWFORMER_GARMENT.measurements } };
  const draft = draftSewformer(garment);
  return {
    spec: templateFor(garment.kind).spec,
    garment,
    panels: draft.panels,
    views: viewsFor(draft.panels, garment.kind),
    decoded: null,
    source: "local-template",
    model: "Local template decoder — not RGB inference",
    panelCount: draft.panels.length,
    stitchCount: draft.stats?.stitches || 0,
    placement: [],
    note: "Local approximation: template parameters and the existing spec decoder. No photo was analysed.",
  };
}

/**
 * Convert an upstream SewFormer spec to the small panel model used by PatternSheet/StitchView.
 * The original spec is retained for panel placement and stitch information.
 */
export function sewformerPreviewFromSpec(spec, meta = {}) {
  const decoded = decodeSpec(spec);
  const panels = decoded.panels.map((panel, index) => {
    // Spec coordinates are y-up; the existing flat-pattern drawing uses y-down. Each preview
    // panel is normalised by its own renderer, so no upstream measurements are rewritten here.
    const pts = panel.pts.map(([x, y]) => [x, -y]);
    return {
      code: String.fromCharCode(65 + (index % 26)),
      name: panel.name,
      label: labelFor(panel.name),
      // Let stitchViews infer halves from the outline. This avoids claiming a cut count that the
      // upstream response did not provide.
      count: 1,
      onFold: false,
      pts,
      darts: [],
      marks: [],
      notches: [],
      saCm: 1,
    };
  });
  const names = panels.map((panel) => panel.name).join(" ").toLowerCase();
  const kind = /trouser|pant|jumpsuit/.test(names) ? "trousers" : /skirt/.test(names) ? "skirt" : "tee";
  const garment = {
    ...LOCAL_SEWFORMER_GARMENT,
    name: meta.name || "Recovered garment preview",
    kind,
    // The upstream spec does not carry body measurements or textile properties. Do not fill
    // those fields with the local preview's reference values.
    fabric: "unspecified",
    gsm: 0,
    measurements: null,
    pattern: { panels },
  };
  const views = viewsFor(panels, kind);
  return {
    spec,
    garment,
    panels,
    views,
    decoded,
    source: meta.source || "sewformer-upstream",
    model: meta.model || "SewFormer upstream service",
    panelCount: decoded.panels.length,
    stitchCount: decoded.stitches.length,
    placement: decoded.panels.map((panel) => ({
      name: panel.name,
      rotation: panel.rotation,
      translation: panel.translation,
    })),
    note: "Upstream pattern response. Front/back flats are a 2D preview, not a draped 3D garment.",
  };
}
