#!/usr/bin/env node
/**
 * `npm run pattern:check` — is every garment on the rack actually drafted, live?
 *
 * The four drafting sources are no longer hand-built look-alikes: one runs the published
 * FreeSewing designs, one evaluates a Seamly `.val` by formula, one runs GarmentCode's garment
 * programs (ported), one applies a SewFormer pattern template's parameters and decodes the spec.
 * All four are therefore
 * capable of failing for reasons that have nothing to do with the atelier's own drawing code
 * — a measurement FreeSewing needs that the body model does not hand over, an option outside
 * the range a design declares, a `.val` node the reader does not implement.
 *
 * This script walks the whole catalogue (10 bodies × 2 layers × 25 garments × four sources =
 * 2 000 drafts), and
 * checks the two things that matter:
 *
 *   1. every draft produces panels, and they pass the cut validator and the production audit;
 *   2. the draft is *parametric* — nudging the garment's ease or length changes the geometry.
 *
 * It runs in plain Node (`vite build --ssr` is not needed: nothing here touches the DOM).
 */

import { FIGURES, LAYERS, garmentsFor } from "../src/data/catalog.js";
import { draftWith } from "../src/engines/index.js";
import { validateCut } from "../src/agents/cutValidator.js";
import { auditPanels } from "../src/agents/patternAgent.js";

const ENGINES = ["freesewing", "seamly", "garmentcode", "sewformer"];

const out = [];
const fail = (message) => {
  out.push(`FAIL  ${message}`);
  process.exitCode = 1;
};
const pass = (message) => out.push(`PASS  ${message}`);

/** A fingerprint of the whole draft: every point of every panel, to a tenth of a millimetre. */
const signature = (panels) =>
  panels.map((p) => `${p.code}:${p.pts.map(([x, y]) => `${x},${y}`).join(" ")}`).join("|");

const started = Date.now();
let drafts = 0;
const designs = new Map();
const byEngine = Object.fromEntries(ENGINES.map((id) => [id, 0]));

for (const engine of ENGINES) {
  for (const figure of FIGURES) {
    for (const layer of LAYERS) {
      for (const garment of garmentsFor(figure.id, layer.id)) {
        drafts += 1;
        const tag = `${engine}/${figure.id}/${layer.id}/${garment.slug}`;
        let draft;
        try {
          draft = await draftWith(engine, garment);
        } catch (err) {
          fail(`${tag}: ${err.message}`);
          continue;
        }
        byEngine[engine] += 1;

        if (!draft.panels.length) {
          fail(`${tag}: no panels`);
          continue;
        }
        if (draft.panels.some((p) => p.pts.length < 3)) fail(`${tag}: a panel under three points`);
        if (draft.panels.some((p) => p.pts.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y)))) {
          fail(`${tag}: a non-finite coordinate`);
        }

        const cut = validateCut(draft.panels, garment);
        if (!cut.pass) fail(`${tag}: validator ${cut.findings.filter((f) => f.severity === "error").map((f) => f.id).join(", ")}`);
        const audit = auditPanels(draft.panels, garment);
        if (!audit.pass) fail(`${tag}: audit ${audit.failures.map((f) => f.id).join(", ")}`);

        const design = draft.stats.design || draft.stats.file;
        if (!design) fail(`${tag}: the engine did not name what drafted it`);
        else designs.set(design, (designs.get(design) || 0) + 1);

        /* parametric: the garment's own numbers must reach the draft. Length is the number
         * every construction reads something in bust / waist / hip / length — but not the
         * same one: Huey has no waist, Sandy has no chest, a long coat is already at its
         * length ceiling. So the probe moves the whole body. */
        const moved = await draftWith(engine, {
          ...garment,
          measurements: {
            ...garment.measurements,
            bust_cm: garment.measurements.bust_cm + 6,
            waist_cm: garment.measurements.waist_cm + 6,
            hip_cm: garment.measurements.hip_cm + 6,
            length_cm: garment.measurements.length_cm + 6,
          },
        });
        if (signature(moved.panels) === signature(draft.panels)) fail(`${tag}: a different body did not change the cut`);
      }
    }
  }
}

if (!process.exitCode) {
  pass(
    `${drafts} drafts (${ENGINES.map((id) => `${byEngine[id]} ${id}`).join(", ")}) — all released by the validator and the audit`
  );
  pass(`every draft re-drafts when the garment's own numbers change`);
  pass(`drafted by ${designs.size} real sources: ${[...designs.keys()].join(", ")}`);
}

console.log("[patterns] live drafting check");
console.log(out.join("\n"));
console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed · ${Date.now() - started} ms`);
process.exit(process.exitCode || 0);
