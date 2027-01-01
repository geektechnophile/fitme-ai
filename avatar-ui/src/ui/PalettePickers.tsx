import { useRef } from 'react';
import { FitIcon } from './icons';
import {
  filterGalleryByMaterial,
  type GalleryItem, type GarmentMaterial, type PaletteColor,
} from './workspaceApi';

/** Fit palette popups: icon-only triggers (no visible label — the tooltip
 * and aria-label carry the meaning) opening popup windows in the Upgrade
 * picker dialog style, with honeycomb block animations (staggered cards
 * spreading in). The colour palette lists the enterprise colourways from
 * GET /v1/palette as swatches; the garment palette lists the garment
 * MATERIAL types from the backend fabric chart with live wardrobe counts.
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
          aria-selected={!value} style={{ animationDelay: '0ms' }} onClick={() => choose('')}>
          <span className="palette-swatch palette-swatch-clear" aria-hidden="true" />
          <span className="palette-choice-name">Garment colour</span>
          <small>keep the garment’s own colour</small>
        </button>
        {colors.map((c, i) => (
          <button key={c.id} type="button" className={`palette-choice${value === c.id ? ' selected' : ''}`}
            aria-selected={value === c.id} style={{ animationDelay: `${(i + 1) * 45}ms` }}
            title={`${c.name} · ${c.hex}`} onClick={() => choose(c.id)}>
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

export function GarmentPalettePicker({ materials, items, value, onChange }: {
  materials: GarmentMaterial[];
  items: GalleryItem[];
  value: string;
  onChange: (value: string) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const selected = materials.find(m => m.id === value);
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) dlg.showModal();
  };
  const choose = (id: string) => { onChange(id); dialogRef.current?.close(); };
  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn palette-trigger"
      aria-haspopup="dialog" aria-label={selected ? `Garment palette (material): ${selected.name}` : 'Choose garment material palette'}
      title={selected ? `Material: ${selected.name}` : 'Garment palette — materials'}
      aria-pressed={selected ? 'true' : 'false'} onClick={open}>
      <FitIcon name="hanger" />
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-dialog" aria-label="Garment palette — materials"
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <h2>Garment palette — materials</h2>
      <div className="garment-grid" role="listbox" aria-label="Garment material types">
        <button type="button" className={`garment-choice${value ? '' : ' selected'}`}
          aria-selected={!value} style={{ animationDelay: '0ms' }} onClick={() => choose('')}>
          <FitIcon name="shirt" />
          <span className="palette-choice-name">All materials</span>
          <small>each garment keeps its own fabric</small>
          <output>{items.length} in wardrobe</output>
        </button>
        {materials.map((material, i) => (
          <button key={material.id} type="button"
            className={`garment-choice${value === material.id ? ' selected' : ''}`}
            aria-selected={value === material.id} style={{ animationDelay: `${(i + 1) * 45}ms` }}
            onClick={() => choose(material.id)}>
            <FitIcon name="shirt" />
            <span className="palette-choice-name">{material.name}</span>
            <small>{[material.fibre, material.weight_gsm ? `${material.weight_gsm} gsm` : '',
                      material.drape, material.use].filter(Boolean).join(' · ')}</small>
            <output>{filterGalleryByMaterial(items, material.id).length} in wardrobe</output>
          </button>
        ))}
      </div>
    </dialog>
  </>;
}
