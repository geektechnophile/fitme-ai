import { motion } from "framer-motion";

/**
 * The left rail: every body, two letters each.
 *
 * Ten figures have to be visible at once — five age bands × two genders — so the rail is a
 * column of tiles narrower than a thumb, each one sharing the height with its nine neighbours
 * (`flex: 1 1 0`), never scrolling. A tile is read rather than recognised: `IB` is the infant
 * boy, `SW` the senior woman. Two letters at this size are legible where a thumbnail of a
 * person is not, and they name the body exactly instead of standing in for it.
 *
 * Nothing is captioned with a word: the two letters are a code, the full name is the
 * `aria-label`/`title`, and the chosen body is marked by a ribbon tick on the rail's edge.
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
            data-code={figure.code}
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
            <span className="avatar-code" aria-hidden="true">
              {figure.code}
            </span>
            <span className="avatar-tick" aria-hidden="true" />
          </motion.button>
        );
      })}
    </aside>
  );
}
