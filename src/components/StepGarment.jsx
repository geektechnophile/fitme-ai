import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { SKETCH_LAYER_ICONS, garmentSymbol } from "../data/icons.js";
import GarmentGlyph from "./GarmentGlyph.jsx";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/** How long the pressed garment is drawn on its card before the board turns over. */
const BEAT = 220;

/**
 * Step 2 — the wardrobe.
 *
 * Two studies, not fifty tiles: the folded stack of base layers and the hooded mantle, each
 * with a dropdown beneath it that lists that layer's twenty-five catalogue garments by name —
 * so both halves of the body's wardrobe (25 inner + 25 outer = 50) are one press away instead
 * of one behind the other. The icon does the explaining; the dropdown carries the words.
 *
 * Pressing a name cuts it: the card redraws that garment from the sprite for a beat, then the
 * board turns over to the drafting sources. Nothing about the choice is guessed downstream —
 * the garment carries its own block, numbers and the rule that classified it.
 */
export default function StepGarment({ figure, layers, racks, onPick, zoom = 1 }) {
  const { ref, style } = useFitTiles({ count: layers.length, wideCols: 2, zoom, max: 300 });
  const [taken, setTaken] = useState(null);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);

  const choose = (layer, garmentId) => {
    const garment = (racks?.[layer.id] || []).find((g) => g.id === garmentId);
    if (!garment) return;
    setTaken({ layer: layer.id, garment });
    clearTimeout(timer.current);
    timer.current = setTimeout(() => onPick(garment), BEAT);
  };

  return (
    <motion.section className="step" aria-label="Choose a garment" {...stepMotion.step}>
      <motion.div
        ref={ref}
        className="grid thumb-grid garment-chooser"
        style={style}
        variants={{ show: { transition: { staggerChildren: 0.08 } } }}
        initial="hidden"
        animate="show"
      >
        {layers.map((layer, i) => {
          const rack = racks?.[layer.id] || [];
          const drawn = taken?.layer === layer.id ? taken.garment : null;
          return (
            <motion.div
              key={layer.id}
              className="card thumb-card chooser-card"
              style={{ "--accent": figure?.accent || "#a33427" }}
              variants={stepMotion.item}
              custom={i}
              data-rack={layer.id}
              data-kind={layer.id}
            >
              <span className="card-glow" />
              <span className="thumb-icon">
                {drawn ? (
                  <GarmentGlyph symbol={garmentSymbol(drawn.figureId, drawn.layerId, drawn.glyph)} />
                ) : (
                  <img src={SKETCH_LAYER_ICONS[layer.id]} alt="" draggable="false" />
                )}
              </span>
              <select
                className="garment-select"
                aria-label={`Choose the ${layer.short} — ${rack.length} in the wardrobe`}
                title={layer.label}
                value={drawn ? drawn.id : ""}
                data-rack={layer.id}
                onChange={(event) => choose(layer, event.target.value)}
              >
                <option value="">{`${layer.label.split(" ")[0]}…`}</option>
                {rack.map((garment) => (
                  <option key={garment.id} value={garment.id}>
                    {garment.name}
                  </option>
                ))}
              </select>
            </motion.div>
          );
        })}
      </motion.div>
    </motion.section>
  );
}
