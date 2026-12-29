import { motion } from "framer-motion";
import { FIGURE_SCALE, SKETCH_FIGURE_ICONS } from "../data/icons.js";

/**
 * The left rail: every body, small.
 *
 * Ten figures have to be visible at once — five age bands × two genders — so the rail is a
 * column of thumbnails narrower than a thumb, each one sharing the height with its nine
 * neighbours (`flex: 1 1 0`), never scrolling. The sketch carries the proportion and the tile
 * scales it by the age band, so a toddler reads small in its box and a man fills his.
 *
 * Nothing is captioned: the name is the `aria-label`/`title`, and the chosen body is marked by
 * a ribbon tick on the rail's edge rather than by a word.
 */
export default function AvatarRail({ figures, value, onPick }) {
  return (
    <aside className="rail" role="group" aria-label="Choose a body">
      {figures.map((figure, i) => {
        const on = value?.id === figure.id;
        return (
          <motion.button
            key={figure.id}
            type="button"
            className={`avatar${on ? " is-on" : ""}`}
            style={{ "--accent": figure.accent }}
            data-kind={figure.id}
            aria-pressed={on}
            aria-label={`Body: ${figure.label}`}
            title={figure.label}
            onClick={() => onPick(figure)}
            initial={{ opacity: 0, x: -10 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.03 * i, duration: 0.28, ease: [0.2, 0.8, 0.2, 1] }}
            whileHover={{ x: 2 }}
            whileTap={{ scale: 0.94 }}
          >
            <img
              src={SKETCH_FIGURE_ICONS[figure.id]}
              alt=""
              draggable="false"
              style={{ transform: `scale(${FIGURE_SCALE[figure.id] ?? 1})` }}
            />
            <span className="avatar-tick" aria-hidden="true" />
          </motion.button>
        );
      })}
    </aside>
  );
}
