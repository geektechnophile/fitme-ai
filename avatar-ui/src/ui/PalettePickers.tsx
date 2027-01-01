import { useRef } from 'react';
import { FitIcon } from './icons';
import {
  GARMENT_PALETTES, filterGalleryByPalette,
  type GalleryItem, type PaletteColor,
} from './workspaceApi';

/** Fit palette popups: icon-only triggers (no visible label — the tooltip
 * and aria-label carry the meaning) opening popup windows in the Upgrade
 * picker dialog style. The colour palette lists the enterprise colourways
 * from GET /v1/palette as swatches; the garment palette lists the fashion
 * enterprise garment categories with live wardrobe counts.
 * CSS: .palette-* in styles.css (built on dialog.picker-dialog). */

export function ColorPalettePicker({ colors, value, onChange, loading }: {
  colors: PaletteColor[];
  value: string;
  onChange: (value: string) => void;
  loading?: boolean;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const selected = colors.find(c => c.id === value);
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open && colors.length) dlg.showModal();
  };
  const choose = (id: string) => { onChange(id); dialogRef.current?.close(); };
  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn palette-trigger"
      aria-haspopup="dialog" aria-label={selected ? `Colour palette: ${selected.name}` : 'Choose colour palette'}
      title={loading ? 'Loading colour palette…' : selected ? `Colour: ${selected.name}` : 'Colour palette'}
      aria-pressed={selected ? 'true' : 'false'} disabled={!colors.length} onClick={open}>
      {selected
        ? <span className="palette-current-swatch" style={{ backgroundColor: selected.hex }} aria-hidden="true" />
        : <FitIcon name="palette" />}
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-dialog" aria-label="Colour palette"
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <h2>Colour palette</h2>
      <div className="palette-grid" role="listbox" aria-label="Enterprise colourways">
        <button type="button" className={`palette-choice${value ? '' : ' selected'}`}
          aria-selected={!value} onClick={() => choose('')}>
          <span className="palette-swatch palette-swatch-clear" aria-hidden="true" />
          <span className="palette-choice-name">Garment colour</span>
          <small>keep the garment’s own colour</small>
        </button>
        {colors.map(c => (
          <button key={c.id} type="button" className={`palette-choice${value === c.id ? ' selected' : ''}`}
            aria-selected={value === c.id} title={`${c.name} · ${c.hex}`} onClick={() => choose(c.id)}>
            <span className="palette-swatch" style={{ backgroundColor: c.hex }} aria-hidden="true" />
            <span className="palette-choice-name">{c.name}</span>
            <small>{[c.family, c.hex].filter(Boolean).join(' · ')}</small>
          </button>
        ))}
      </div>
      {!colors.length && <p className="picker-empty">No colours loaded — the palette service is unreachable right now.</p>}
    </dialog>
  </>;
}

export function GarmentPalettePicker({ items, value, onChange }: {
  items: GalleryItem[];
  value: string;
  onChange: (value: string) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const selected = GARMENT_PALETTES.find(p => p.id === value);
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) dlg.showModal();
  };
  const choose = (id: string) => { onChange(id); dialogRef.current?.close(); };
  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn palette-trigger"
      aria-haspopup="dialog" aria-label={selected ? `Garment palette: ${selected.name}` : 'Choose garment palette'}
      title={selected ? `Garment palette: ${selected.name}` : 'Garment palette'}
      aria-pressed={selected ? 'true' : 'false'} onClick={open}>
      <FitIcon name="hanger" />
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-dialog" aria-label="Garment palette"
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <h2>Garment palette</h2>
      <div className="garment-grid" role="listbox" aria-label="Fashion garment categories">
        <button type="button" className={`garment-choice${value ? '' : ' selected'}`}
          aria-selected={!value} onClick={() => choose('')}>
          <FitIcon name="shirt" />
          <span className="palette-choice-name">All garments</span>
          <small>every category</small>
          <output>{items.length} in wardrobe</output>
        </button>
        {GARMENT_PALETTES.map(palette => (
          <button key={palette.id} type="button"
            className={`garment-choice${value === palette.id ? ' selected' : ''}`}
            aria-selected={value === palette.id} onClick={() => choose(palette.id)}>
            <FitIcon name="shirt" />
            <span className="palette-choice-name">{palette.name}</span>
            <small>{palette.description}</small>
            <output>{filterGalleryByPalette(items, palette.id).length} in wardrobe</output>
          </button>
        ))}
      </div>
    </dialog>
  </>;
}
