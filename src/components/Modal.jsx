import { AnimatePresence, motion } from "framer-motion";
import { useEffect } from "react";

/**
 * A wax-sealed modal. One at a time, dismissed by the seal, the scrim or Escape.
 * Rendered above everything else; the parent owns `open` so animation can play out.
 */
export default function Modal({ open, onClose, title, kicker, accent = "#c9a227", wide = false, children }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="modal-scrim"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.25 }}
          onClick={onClose}
          role="presentation"
        >
          <motion.div
            className={`modal${wide ? " modal-wide" : ""}`}
            role="dialog"
            aria-modal="true"
            aria-label={title}
            style={{ "--accent": accent }}
            initial={{ opacity: 0, scale: 0.92, rotateX: -12, y: 26 }}
            animate={{ opacity: 1, scale: 1, rotateX: 0, y: 0 }}
            exit={{ opacity: 0, scale: 0.94, y: 14, transition: { duration: 0.18 } }}
            transition={{ type: "spring", stiffness: 220, damping: 24 }}
            onClick={(event) => event.stopPropagation()}
          >
            <span className="modal-corner tl" />
            <span className="modal-corner tr" />
            <span className="modal-corner bl" />
            <span className="modal-corner br" />
            <header className="modal-head">
              <div>
                <p className="kicker">{kicker}</p>
                <h2>{title}</h2>
              </div>
              <button className="seal" onClick={onClose} aria-label="Close">
                <svg viewBox="0 0 40 40" aria-hidden="true">
                  <circle cx="20" cy="20" r="17" fill="none" stroke="currentColor" strokeWidth="1.4" />
                  <circle cx="20" cy="20" r="13" fill="none" stroke="currentColor" strokeWidth="0.6" strokeDasharray="2 3" />
                  <path d="M13 13 L27 27 M27 13 L13 27" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
              </button>
            </header>
            <div className="modal-body">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
