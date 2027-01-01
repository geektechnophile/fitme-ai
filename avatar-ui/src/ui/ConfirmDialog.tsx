import { useEffect, useRef } from 'react';

/** Shared destructive-action confirmation: a modal dialog with the action
 * named in the body, Cancel focused-safe, and a danger-styled confirm.
 * Rendered only while open; the parent clears its state in both handlers
 * (Escape fires cancel+close, both idempotent here). */
export function ConfirmDialog({ title, body, confirmLabel = 'Delete', onConfirm, onCancel }: {
  title: string;
  body: string;
  confirmLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) dlg.showModal();
  }, []);

  return <dialog ref={dialogRef} className="confirm-dialog" aria-label={title}
    onCancel={onCancel} onClose={onCancel}>
    <div className="sheet">
      <h2>{title}</h2>
      <p className="confirm-body">{body}</p>
      <div className="confirm-actions">
        <button type="button" onClick={onCancel}>Cancel</button>
        <button type="button" className="confirm-danger" onClick={onConfirm}>{confirmLabel}</button>
      </div>
    </div>
  </dialog>;
}
