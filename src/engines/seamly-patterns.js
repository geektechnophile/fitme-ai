/**
 * The atelier's Seamly pattern files.
 *
 * These are `.val` documents in Valentina's own schema — points as calculations, outlines as
 * detail nodes, increments as `#variables` — and every coordinate in them is a **formula**
 * over SeamlyMe measurements and the garment's increments:
 *
 *     <point type="endLine" name="D" basePoint="C" angle="0" length="chest_circ/4+#ease/2"/>
 *
 * Nothing is baked. The engine writes the file for this garment (filling `#ease`, `#length`,
 * `#sleeve`, `#hem`, `#sa` from the plan), reads it back with `val.js`, and draws the panels
 * the formulas produce. That is the same loop a tailor runs in Seamly2D: measurement file in,
 * pattern file evaluated, pieces out.
 *
 * Three template families cover the rack: `bodice` (with a sleeve draw when the garment has
 * one), `skirt`, and `trouser`. A coat is a bodice at a longer `#length`; a cape is a skirt
 * at a wider `#hem`; shorts are trousers at a shorter `#inseam` — the increments carry the
 * difference, exactly as they would in the application.
 *
 * Angles are degrees counter-clockwise with y down (Valentina's canvas): 0 points along +x,
 * -90 points down the sheet.
 */

const head = (increments) => `<?xml version="1.0" encoding="UTF-8"?>
<!--Written by the Loomspire atelier in Seamly2D's pattern format (schema 0.2.4).-->
<pattern>
    <version>0.2.4</version>
    <unit>cm</unit>
    <author>Loomspire atelier</author>
    <description>parametric draft — evaluated at render time</description>
    <measurements/>
    <increments>
${increments
  .map(([name, formula]) => `        <increment name="#${name}" formula="${formula}" description="Loomspire ${name}"/>`)
  .join("\n")}
    </increments>`;

const prior = (last) => (last ? `    ${last}\n` : "");

/* ------------------------------------------------------------------ bodice */

const frontBodice = (kind) => `
    <draw name="front">
        <calculation>
            <point type="single" id="1" name="A" x="0" y="0"/>
            <point type="endLine" id="2" name="B" basePoint="1" angle="0" length="neck_circ/${kind === "vest" ? 5.4 : 5}+1"/>
            <point type="endLine" id="3" name="S" basePoint="2" angle="-14" length="shoulder_width/2"/>
            <point type="single" id="4" name="C" x="0" y="chest_circ/8+10+#ease/2"/>
            <point type="single" id="5" name="AC" x="(chest_circ/4+#ease/2)*0.62" y="chest_circ/8+10+#ease/2-2.6"/>
            <point type="single" id="6" name="D" x="chest_circ/4+#ease/2" y="chest_circ/8+10+#ease/2"/>
            <point type="single" id="7" name="H" x="0" y="#length"/>
            <point type="single" id="8" name="G" x="chest_circ/4+#ease/2+#hem" y="#length"/>
            <spline id="9" type="path">
                <pathPoint point="A" angle="0" k="0.55"/>
                <pathPoint point="B" angle="72" k="0.45"/>
            </spline>
            <spline id="10" type="path">
                <pathPoint point="S" angle="-72" k="0.45"/>
                <pathPoint point="AC" angle="-24" k="0.5"/>
                <pathPoint point="D" angle="-4" k="0.35"/>
            </spline>
            <notch point="D" angle="0"/>
            <notch point="S" angle="-14"/>
        </calculation>
        <details>
            <detail name="BODICE FRONT" quantity="2">
                <nodes>
                    <node idObject="9"/>
                    <node idObject="3"/>
                    <node idObject="10"/>
                    <node idObject="8"/>
                    <node idObject="7"/>
                </nodes>
            </detail>
        </details>
    </draw>`;

const backBodice = () => `
    <draw name="back">
        <calculation>
            <point type="single" id="11" name="A" x="0" y="0"/>
            <point type="endLine" id="12" name="B" basePoint="11" angle="-8" length="neck_circ/6+0.6"/>
            <point type="endLine" id="13" name="S" basePoint="12" angle="-16" length="shoulder_width/2-0.4"/>
            <point type="single" id="14" name="C" x="0" y="chest_circ/8+11+#ease/2"/>
            <point type="single" id="15" name="AC" x="(chest_circ/4+#ease/2)*0.6" y="chest_circ/8+11+#ease/2-3"/>
            <point type="single" id="16" name="D" x="chest_circ/4+#ease/2" y="chest_circ/8+11+#ease/2"/>
            <point type="single" id="17" name="H" x="0" y="#length+0.6"/>
            <point type="single" id="18" name="G" x="chest_circ/4+#ease/2+#hem" y="#length+0.6"/>
            <spline id="19" type="path">
                <pathPoint point="A" angle="-8" k="0.5"/>
                <pathPoint point="B" angle="64" k="0.4"/>
            </spline>
            <spline id="20" type="path">
                <pathPoint point="S" angle="-76" k="0.45"/>
                <pathPoint point="AC" angle="-26" k="0.5"/>
                <pathPoint point="D" angle="-4" k="0.35"/>
            </spline>
            <notch point="D" angle="0"/>
            <notch point="S" angle="-16"/>
        </calculation>
        <details>
            <detail name="BODICE BACK" quantity="1" onFold="true">
                <nodes>
                    <node idObject="19"/>
                    <node idObject="13"/>
                    <node idObject="20"/>
                    <node idObject="18"/>
                    <node idObject="17"/>
                </nodes>
            </detail>
        </details>
    </draw>`;

const sleeve = () => `
    <draw name="sleeve">
        <calculation>
            <point type="single" id="21" name="T" x="0" y="0"/>
            <point type="endLine" id="22" name="L" basePoint="21" angle="200" length="armhole_circ/2+2"/>
            <point type="endLine" id="23" name="R" basePoint="21" angle="-20" length="armhole_circ/2+2"/>
            <point type="endLine" id="24" name="LC" basePoint="22" angle="-90" length="#sleeve"/>
            <point type="endLine" id="25" name="RC" basePoint="23" angle="-90" length="#sleeve"/>
            <spline id="26" type="path">
                <pathPoint point="L" angle="120" k="0.42"/>
                <pathPoint point="T" angle="86" k="0.5"/>
                <pathPoint point="R" angle="60" k="0.42"/>
            </spline>
            <notch point="T" angle="90"/>
            <notch point="L" angle="200"/>
        </calculation>
        <details>
            <detail name="SLEEVE" quantity="2">
                <nodes>
                    <node idObject="26"/>
                    <node idObject="25"/>
                    <node idObject="24"/>
                </nodes>
            </detail>
        </details>
    </draw>`;

/* ------------------------------------------------------------------- skirt */

/**
 * A skirt panel is a trapezoid: waist seam along the top, side seam out to the hip and the
 * hem, hem across, centre front up the fold. The outline starts at the centre line (W) so
 * the polygon closes on the fold, never across the panel.
 */
const skirtPanel = (id, title, label, quantity, onFold, extra = "") => `
    <draw name="${title}">
        <calculation>
            <point type="single" id="${id}1" name="W" x="0" y="0"/>
            <point type="endLine" id="${id}2" name="WS" basePoint="${id}1" angle="0" length="waist_circ/4+#ease/2${extra}"/>
            <point type="single" id="${id}3" name="HP" x="hip_circ/4+#ease/2${extra}" y="waist_to_hip"/>
            <point type="single" id="${id}4" name="HG" x="waist_circ/4+#ease/2+#hem${extra}" y="#length"/>
            <point type="single" id="${id}5" name="HB" x="0" y="#length"/>
            <notch point="HP" angle="0"/>
            <notch point="WS" angle="90"/>
        </calculation>
        <details>
            <detail name="${label}" quantity="${quantity}"${onFold ? ' onFold="true"' : ""}>
                <nodes>
                    <node idObject="${id}1"/>
                    <node idObject="${id}2"/>
                    <node idObject="${id}3"/>
                    <node idObject="${id}4"/>
                    <node idObject="${id}5"/>
                </nodes>
            </detail>
        </details>
    </draw>`;

const waistband = (id, lengthFormula) => `
    <draw name="waistband">
        <calculation>
            <point type="single" id="${id}1" name="WA" x="0" y="0"/>
            <point type="endLine" id="${id}2" name="WB" basePoint="${id}1" angle="0" length="${lengthFormula}"/>
            <point type="endLine" id="${id}3" name="WC" basePoint="${id}2" angle="-90" length="3.5"/>
            <point type="endLine" id="${id}4" name="WD" basePoint="${id}1" angle="-90" length="3.5"/>
            <notch point="${id}4" angle="90"/>
        </calculation>
        <details>
            <detail name="WAISTBAND" quantity="1">
                <nodes>
                    <node idObject="${id}1"/>
                    <node idObject="${id}2"/>
                    <node idObject="${id}3"/>
                    <node idObject="${id}4"/>
                </nodes>
            </detail>
        </details>
    </draw>`;

const skirt = () =>
  skirtPanel(3, "front", "SKIRT FRONT", 2, false) +
  skirtPanel(5, "back", "SKIRT BACK", 1, true, "+0.4") +
  waistband(6, "waist_circ+2");

/* ----------------------------------------------------------------- trouser */

/**
 * A trouser panel is a leg: waist seam, side seam down through the knee, hem, inseam up to
 * the crotch, crotch seam back to the centre line, centre line up to the waist.
 */
const trouserPanel = (id, title, label, quantity, extra = "") => `
    <draw name="${title}">
        <calculation>
            <point type="single" id="${id}1" name="W" x="0" y="0"/>
            <point type="endLine" id="${id}2" name="WS" basePoint="${id}1" angle="0" length="waist_circ/4+#ease/2${extra}"/>
            <point type="single" id="${id}3" name="HK" x="waist_circ/4+#ease/2-2" y="waist_to_seat+#inseam/2"/>
            <point type="single" id="${id}4" name="HO" x="waist_circ/4+#ease/2-4${extra}" y="waist_to_seat+#inseam"/>
            <point type="single" id="${id}5" name="HI" x="hip_circ/16" y="waist_to_seat+#inseam"/>
            <point type="single" id="${id}6" name="CC" x="hip_circ/16" y="waist_to_seat"/>
            <point type="single" id="${id}7" name="C" x="0" y="waist_to_seat"/>
            <spline id="${id}8" type="path">
                <pathPoint point="WS" angle="-84" k="0.5"/>
                <pathPoint point="HK" angle="-88" k="0.5"/>
                <pathPoint point="HO" angle="-92" k="0.3"/>
            </spline>
            <notch point="HK" angle="0"/>
            <notch point="WS" angle="90"/>
        </calculation>
        <details>
            <detail name="${label}" quantity="${quantity}">
                <nodes>
                    <node idObject="${id}1"/>
                    <node idObject="${id}8"/>
                    <node idObject="${id}5"/>
                    <node idObject="${id}6"/>
                    <node idObject="${id}7"/>
                </nodes>
            </detail>
        </details>
    </draw>`;

const trouser = () =>
  trouserPanel(4, "front", "TROUSER FRONT", 2) + trouserPanel(7, "back", "TROUSER BACK", 2, "+0.6") + waistband(9, "waist_circ+2");

export const SEAMLY_TEMPLATES = {
  bodice: {
    file: "bodice.val",
    increments: [
      ["ease", "6"],
      ["length", "62"],
      ["sleeve", "20"],
      ["hem", "0"],
      ["sa", "1"],
    ],
    draws: (kind, { sleeve: withSleeve = true } = {}) =>
      frontBodice(kind) + backBodice() + (withSleeve ? sleeve() : ""),
  },
  skirt: {
    file: "skirt.val",
    increments: [
      ["ease", "4"],
      ["length", "58"],
      ["hem", "6"],
      ["sa", "1"],
    ],
    draws: () => skirt(),
  },
  trouser: {
    file: "trouser.val",
    increments: [
      ["ease", "6"],
      ["inseam", "76"],
      ["hem", "4"],
      ["sa", "1"],
    ],
    draws: () => trouser(),
  },
};

/** Builds the whole `.val` text for one template with this garment's increments. */
export function seamlyTemplateSource(name, kind, increments, options = {}) {
  const template = SEAMLY_TEMPLATES[name];
  if (!template) throw new Error(`unknown Seamly template \`${name}\``);
  const merged = template.increments.map(([key, fallback]) => [key, increments[key] ?? fallback]);
  return `${head(merged)}${template.draws(kind, options)}\n</pattern>\n`;
}
