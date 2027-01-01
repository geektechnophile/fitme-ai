import { useEffect, useRef, useState, type ReactNode } from 'react';

/** Upgrade-style item picker (ported from avatar-ui/upgrade image-picker.js):
 * a trigger showing the current selection; open it for a popup dialog with
 * the item image large, its name announced live, a `n / total` count,
 * ‹ › buttons, a browse slider, touch-swipe on the picture, arrow keys,
 * and a Select button. Items without a preview image fall back to an
 * initials tile inside the same picture frame. Styling is the Upgrade
 * bundle's picker CSS, copied exactly into styles.css (.picker-*). */

export interface PickerItem {
  value: string;
  label: string;
  imageUrl?: string | null;
}

function initials(label: string): string {
  const words = label.split(/[^A-Za-z0-9]+/).filter(Boolean);
  const first = words[0]?.[0] ?? '?';
  const second = words[1]?.[0] ?? '';
  return (first + second).toUpperCase();
}

export function ImagePicker({ ariaLabel, items, value, onChange, emptyText, disabled, triggerIcon, onDeleteItem, onDeleteAll, openSignal }: {
  ariaLabel: string;
  items: PickerItem[];
  value: string;
  onChange: (value: string) => void;
  emptyText: string;
  disabled?: boolean;
  /** When set, the popup offers a danger button deleting the item on
   * screen (the parent confirms and refreshes; the index clamps). */
  onDeleteItem?: (value: string) => void;
  /** When set (and more than one item exists), the popup footer offers
   * deleting every item (the parent confirms). */
  onDeleteAll?: () => void;
  /** Icon-only trigger (Fit single-line toolbar); the popup itself is
   * unchanged. The selected label moves into aria-label/title. */
  triggerIcon?: ReactNode;
  /** Bump to open the popup programmatically (it lands on `value`). */
  openSignal?: number;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [index, setIndex] = useState(0);
  const [imgOk, setImgOk] = useState(false);
  const touchX = useRef<number | null>(null);

  const selected = items.find(it => it.value === value);
  const shownIndex = Math.min(index, Math.max(0, items.length - 1));
  const row = items[shownIndex];

  useEffect(() => { setImgOk(false); }, [index, row?.imageUrl]);

  const open = () => {
    const dlg = dialogRef.current;
    if (!dlg || dlg.open || items.length === 0) return;
    setIndex(Math.max(0, items.findIndex(it => it.value === value)));
    dlg.showModal();
  };
  const move = (i: number) => setIndex(Math.max(0, Math.min(items.length - 1, i)));

  const lastSignal = useRef(0);
  useEffect(() => {
    if (openSignal && openSignal !== lastSignal.current) {
      lastSignal.current = openSignal;
      open();
    }
  }, [openSignal]);

  return <>
    <button ref={triggerRef} type="button"
      className={triggerIcon ? 'fit-icon-btn picker-icon-trigger' : 'picker-trigger'} aria-haspopup="dialog"
      aria-label={triggerIcon ? (selected ? `${ariaLabel}: ${selected.label}` : ariaLabel) : ariaLabel}
      aria-pressed={triggerIcon ? (selected ? 'true' : 'false') : undefined}
      disabled={disabled || items.length === 0}
      title={triggerIcon ? (selected?.label ?? emptyText) : items.length ? 'Open selection' : emptyText}
      onClick={open}>
      {triggerIcon ?? (selected ? selected.label : items.length ? 'Browse and select  ›' : emptyText)}
    </button>
    <dialog ref={dialogRef} className="picker-dialog" aria-label={ariaLabel}
      onClose={() => triggerRef.current?.focus()}
      onKeyDown={e => {
        if ((e.target as HTMLElement)?.tagName === 'INPUT') return;
        if (e.key === 'ArrowLeft') { e.preventDefault(); move(index - 1); }
        else if (e.key === 'ArrowRight') { e.preventDefault(); move(index + 1); }
      }}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <h2>{ariaLabel}</h2>
      {row ? <>
        <div className={`picker-popup-image${row.imageUrl && imgOk ? '' : ' placeholder'}`}
          onTouchStart={e => { touchX.current = e.touches[0]?.clientX ?? null; }}
          onTouchEnd={e => {
            const x = e.changedTouches[0]?.clientX;
            if (touchX.current !== null && x !== undefined && Math.abs(x - touchX.current) > 45) {
              move(index + (x < touchX.current ? 1 : -1));
            }
            touchX.current = null;
          }}>
          {row.imageUrl && imgOk
            ? <img src={row.imageUrl} alt="" onError={() => setImgOk(false)} />
            : <span className="picker-initials" aria-hidden="true">{initials(row.label)}</span>}
          {row.imageUrl && !imgOk && (
            <img src={row.imageUrl} alt="" className="picker-probe"
              onLoad={() => setImgOk(true)} onError={() => setImgOk(false)} />)}
        </div>
        <p className="picker-popup-name" aria-live="polite">{row.label}</p>
        <output className="picker-count">{shownIndex + 1} / {items.length}</output>
        <div className="picker-controls">
          <button type="button" aria-label="Previous item" disabled={shownIndex === 0}
            onClick={() => move(shownIndex - 1)}>‹</button>
          <input type="range" min="0" step="1" max={String(items.length - 1)} value={shownIndex}
            aria-label="Browse items"
            aria-valuetext={`${shownIndex + 1} of ${items.length}: ${row.label}`}
            onChange={e => move(Number(e.target.value))} />
          <button type="button" aria-label="Next item" disabled={shownIndex === items.length - 1}
            onClick={() => move(shownIndex + 1)}>›</button>
        </div>
        <button type="button" className="picker-choose" onClick={() => {
          onChange(row.value);
          dialogRef.current?.close();
        }}>Select</button>
        {onDeleteItem && <button type="button" className="picker-delete"
          aria-label={`Delete ${row.label}`} onClick={() => onDeleteItem(row.value)}>
          Delete this item</button>}
        {onDeleteAll && items.length > 1 && <button type="button" className="picker-delete-all"
          onClick={onDeleteAll}>Delete all items</button>}
      </> : <p className="picker-empty">{emptyText}</p>}
    </dialog>
  </>;
}
