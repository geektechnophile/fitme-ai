import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef } from "react";
import { IconCheck, IconClose, IconCopy } from "./Icons.jsx";

const CHANNEL_LABEL = { ui: "UI", api: "API", state: "STATE" };

/**
 * The live ledger: every UI event and every mock-backend exchange, newest last. It is
 * raw log data rather than interface copy, and it is the same buffer the copy seal
 * serialises — shown so the debug story can be watched while clicking.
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
              <span className="drawer-mark" aria-hidden="true">
                <i />
              </span>
              <button className="icon-btn small" onClick={onClose} aria-label="Close ledger" title="Close">
                <IconClose />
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
            </div>

            <footer className="drawer-foot">
              <button type="button" className="icon-btn small" onClick={onCopy} aria-label="Copy debug log" title="Copy debug log">
                {copyState === "done" ? <IconCheck /> : <IconCopy />}
              </button>
            </footer>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
