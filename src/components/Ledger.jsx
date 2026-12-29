import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef } from "react";

const CHANNEL_LABEL = { ui: "UI", api: "API", state: "STATE" };

/**
 * The live ledger: every UI event and every mock-backend exchange, newest last.
 * It is the same buffer the copy button serialises, shown so you can watch it grow.
 */
export default function Ledger({ open, onClose, entries, onCopy, copyState }) {
  const listRef = useRef(null);

  useEffect(() => {
    if (open && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [open, entries.length]);

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div className="drawer-scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.aside
            className="drawer"
            initial={{ x: "104%" }}
            animate={{ x: 0 }}
            exit={{ x: "104%" }}
            transition={{ type: "spring", stiffness: 260, damping: 30 }}
            aria-label="Session ledger"
          >
            <header className="drawer-head">
              <div>
                <p className="kicker">Session ledger</p>
                <h2>Every line we wrote</h2>
              </div>
              <button className="seal small" onClick={onClose} aria-label="Close ledger">
                <svg viewBox="0 0 40 40" aria-hidden="true">
                  <circle cx="20" cy="20" r="17" fill="none" stroke="currentColor" strokeWidth="1.4" />
                  <path d="M13 13 L27 27 M27 13 L13 27" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
              </button>
            </header>

            <div className="drawer-log" ref={listRef}>
              {entries.map((entry) => (
                <div key={entry.seq} className={`log-line ch-${entry.channel}`}>
                  <span className="log-t">{`${entry.t}`.padStart(6, "0")}</span>
                  <span className="log-ch">{CHANNEL_LABEL[entry.channel] || entry.channel}</span>
                  <span className="log-msg">{entry.message}</span>
                </div>
              ))}
              {!entries.length && <p className="drawer-empty">Nothing yet. Pick a body to begin.</p>}
            </div>

            <footer className="drawer-foot">
              <span className="drawer-count">{entries.length} lines buffered</span>
              <button type="button" className="copy-btn compact" onClick={onCopy}>
                <span className="copy-icon" aria-hidden="true">
                  {copyState === "done" ? "✓" : "⧉"}
                </span>
                <span className="copy-text">
                  <strong>{copyState === "done" ? "Copied" : "Copy bundle"}</strong>
                  <small>UI + backend</small>
                </span>
              </button>
            </footer>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
