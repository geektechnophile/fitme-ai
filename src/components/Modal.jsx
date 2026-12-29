import { AnimatePresence, motion } from "framer-motion";
import { useEffect } from "react";
import { IconClose } from "./Icons.jsx";

/**
 * One wax-sealed popup at a time, unlabelled by design: `label` is only the accessible
 * name. Dismiss with the seal, the scrim or Escape.
 */
export default function Modal({ open, onClose, label, accent = "#c9a227", wide = false, children }) {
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
            aria-label={label}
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
            <button className="seal" onClick={onClose} aria-label="Close" title="Close">
              <IconClose />
            </button>
            <div className="modal-body">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
