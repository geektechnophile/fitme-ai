import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { FitIcon } from './icons';
import {
  colorSpecs, filterGalleryByMaterial, GARMENT_CATEGORIES, garmentCategoryFor,
  type GalleryItem, type GarmentMaterial, type PaletteColor,
} from './workspaceApi';

/** Fit palette popups: icon-only triggers (no visible label — the tooltip
 * and aria-label carry the meaning) opening popup windows in the Upgrade
 * picker dialog style, with honeycomb block animations (staggered cards
 * spreading in). The colour screen groups the enterprise colourways by
 * family with a live COLOR SPECS panel (HEX/RGB/CMYK/Lab); the garment
 * screen browses the wardrobe by category rail with a preview pane; the
 * garment-palette (material) screen lists the backend fabric chart with
 * live wardrobe counts. CSS: .palette-* / .color-* / .garment-* in
 * styles.css (built on dialog.picker-dialog). */

export function ColorPalettePicker({ colors, value, onChange, loading }: {
  colors: PaletteColor[];
  value: string;
  onChange: (value: string) => void;
  loading?: boolean;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const selected = colors.find(c => c.id === value);
  const preview = colors.find(c => c.id === previewId) ?? selected ?? null;
  const specs = preview ? colorSpecs(preview.hex) : null;
  const pantone = preview && typeof (preview as { pantone?: unknown }).pantone === 'string'
    ? String((preview as { pantone?: unknown }).pantone) : '';
  const groups = useMemo(() => {
    const map = new Map<string, PaletteColor[]>();
    for (const c of colors) {
      const key = (c.family ?? '').trim();
      const arr = map.get(key) ?? [];
      arr.push(c);
      map.set(key, arr);
    }
    return [...map.entries()].map(([family, items]) => ({ family, items }));
  }, [colors]);
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open && colors.length) {
      setPreviewId(value || null);
      dlg.showModal();
    }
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
    <dialog ref={dialogRef} className="picker-dialog palette-dialog palette-screen-dialog" aria-label="Colour palette"
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <h2>Colour palette</h2>
      <div className="color-screen">
        <div className="color-groups">
          <button type="button" className={`color-clear${value ? '' : ' selected'}`}
            aria-selected={!value} onClick={() => choose('')}
            onMouseEnter={() => setPreviewId(null)} onFocus={() => setPreviewId(null)}>
            <span className="palette-swatch palette-swatch-clear" aria-hidden="true" />
            <span className="palette-choice-name">Garment colour</span>
            <small>keep the garment’s own colour</small>
          </button>
          {groups.map(group => <section key={group.family || '(all)'} className="color-group">
            <h3>{group.family || 'Enterprise colourways'} <output>{group.items.length}</output></h3>
            <div className="color-swatches" role="listbox"
              aria-label={`${group.family || 'Enterprise'} colourways`}>
              {group.items.map((c, i) => (
                <button key={c.id} type="button"
                  className={`color-tile${value === c.id ? ' selected' : ''}${preview?.id === c.id ? ' previewed' : ''}`}
                  aria-selected={value === c.id} style={{ animationDelay: `${i * 40}ms` }}
                  title={`${c.name} · ${c.hex}`}
                  onMouseEnter={() => setPreviewId(c.id)} onFocus={() => setPreviewId(c.id)}
                  onClick={() => choose(c.id)}>
                  <span className="palette-swatch" style={{ backgroundColor: c.hex }} aria-hidden="true" />
                  <span className="color-tile-name">{c.name}</span>
                </button>
              ))}
            </div>
          </section>)}
          {!colors.length && <p className="picker-empty">No colours loaded — the palette service is unreachable right now.</p>}
        </div>
        <aside className="specs-panel" aria-live="polite" aria-label="Colour specifications">
          <h3>Colour specs</h3>
          {preview && specs ? <>
            <div className="specs-swatch" style={{ backgroundColor: preview.hex }} aria-hidden="true" />
            <p className="specs-name">{preview.name}</p>
            <dl className="specs-list">
              <div className="specs-row"><dt>Hex</dt><dd>{specs.hex}</dd></div>
              <div className="specs-row"><dt>RGB</dt><dd>{specs.rgb}</dd></div>
              <div className="specs-row"><dt>CMYK</dt><dd>{specs.cmyk}</dd></div>
              <div className="specs-row"><dt>Lab</dt><dd>{specs.lab}</dd></div>
              {pantone && <div className="specs-row"><dt>Pantone</dt><dd>{pantone}</dd></div>}
              {preview.family && <div className="specs-row"><dt>Family</dt><dd>{preview.family}</dd></div>}
            </dl>
          </> : <p className="ws-dim">Hover or tap a colour to see its specifications.</p>}
        </aside>
      </div>
    </dialog>
  </>;
}

export interface GarmentTileItem {
  value: string;
  label: string;
  name: string;
  imageUrl?: string | null;
  category?: string;
  built?: boolean;
}

function garmentInitials(label: string): string {
  const words = label.split(/[^A-Za-z0-9]+/).filter(Boolean);
  const first = words[0]?.[0] ?? '?';
  const second = words[1]?.[0] ?? '';
  return (first + second).toUpperCase();
}

/** Wardrobe browser screen (Fit garment): category rail (Tops, Bottoms,
 * Outerwear …) + garment tile grid + live preview pane, in the reference
 * picker-screen style. The rail opens on the selected garment's category
 * and the highlighted rail entry follows the browse selection. */
export function GarmentPicker({ ariaLabel = 'Choose garment', items, value, onChange, emptyText, disabled, triggerIcon }: {
  ariaLabel?: string;
  items: GarmentTileItem[];
  value: string;
  onChange: (value: string) => void;
  emptyText: string;
  disabled?: boolean;
  triggerIcon?: ReactNode;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [activeCat, setActiveCat] = useState<string>('All');
  const [previewValue, setPreviewValue] = useState<string | null>(null);
  const [imgOk, setImgOk] = useState(false);
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const it of items) {
      const c = garmentCategoryFor(it);
      m.set(c, (m.get(c) ?? 0) + 1);
    }
    return m;
  }, [items]);
  const cats = GARMENT_CATEGORIES.filter(c => counts.has(c));
  const selectedItem = items.find(i => i.value === value);
  const visible = activeCat === 'All' ? items : items.filter(i => garmentCategoryFor(i) === activeCat);
  const previewItem = items.find(i => i.value === previewValue) ?? selectedItem ?? visible[0] ?? null;
  useEffect(() => { setImgOk(false); }, [previewItem?.value, previewItem?.imageUrl]);
  const open = () => {
    const dlg = dialogRef.current;
    if (!dlg || dlg.open || items.length === 0) return;
    setActiveCat(selectedItem ? garmentCategoryFor(selectedItem) : 'All');
    setPreviewValue(value || null);
    dlg.showModal();
  };
  const choose = (v: string) => { onChange(v); dialogRef.current?.close(); };
  return <>
    <button ref={triggerRef} type="button"
      className={triggerIcon ? 'fit-icon-btn picker-icon-trigger' : 'picker-trigger'} aria-haspopup="dialog"
      aria-label={triggerIcon && selectedItem ? `${ariaLabel}: ${selectedItem.label}` : ariaLabel}
      aria-pressed={triggerIcon ? (selectedItem ? 'true' : 'false') : undefined}
      disabled={disabled || items.length === 0}
      title={triggerIcon ? (selectedItem?.label ?? emptyText) : items.length ? 'Open garment browser' : emptyText}
      onClick={open}>
      {triggerIcon ?? (selectedItem ? selectedItem.label : items.length ? 'Browse garments  ›' : emptyText)}
    </button>
    <dialog ref={dialogRef} className="picker-dialog garment-screen-dialog" aria-label={ariaLabel}
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <h2>{ariaLabel}</h2>
      <div className="garment-screen">
        <nav className="garment-rail" aria-label="Garment categories">
          <button type="button" className={activeCat === 'All' ? 'active' : ''}
            aria-pressed={activeCat === 'All'}
            onClick={() => setActiveCat('All')}>
            <span>All garments</span><output>{items.length}</output>
          </button>
          {cats.map(cat => (
            <button key={cat} type="button" className={activeCat === cat ? 'active' : ''}
              aria-pressed={activeCat === cat}
              onClick={() => setActiveCat(cat)}>
              <span>{cat}</span><output>{counts.get(cat)}</output>
            </button>
          ))}
        </nav>
        <div className="garment-tiles" role="listbox" aria-label="Garments">
          {visible.map((item, i) => (
            <button key={item.value} type="button"
              className={`garment-tile${value === item.value ? ' selected' : ''}${previewItem?.value === item.value ? ' previewed' : ''}`}
              aria-selected={value === item.value} style={{ animationDelay: `${i * 35}ms` }}
              title={item.label}
              onMouseEnter={() => setPreviewValue(item.value)}
              onFocus={() => setPreviewValue(item.value)}
              onClick={() => choose(item.value)}>
              <span className="garment-tile-img">
                {item.imageUrl
                  ? <img src={item.imageUrl} alt="" loading="lazy"
                      onError={e => { (e.target as HTMLImageElement).style.visibility = 'hidden'; }} />
                  : garmentInitials(item.name)}
              </span>
              <span className="garment-tile-name">{item.name}</span>
              <small>{garmentCategoryFor(item)}{item.built ? '' : ' · not built'}</small>
            </button>
          ))}
          {!visible.length && <p className="picker-empty">{emptyText}</p>}
        </div>
        <aside className="garment-preview" aria-live="polite" aria-label="Garment preview">
          {previewItem ? <>
            <div className="garment-preview-img">
              {previewItem.imageUrl && imgOk
                ? <img src={previewItem.imageUrl} alt="" />
                : <span className="garment-preview-initials" aria-hidden="true">{garmentInitials(previewItem.name)}</span>}
              {previewItem.imageUrl && !imgOk && (
                <img src={previewItem.imageUrl} alt="" className="picker-probe"
                  onLoad={() => setImgOk(true)} onError={() => setImgOk(false)} />)}
            </div>
            <p className="garment-preview-name">{previewItem.name}</p>
            <small className="garment-preview-meta">
              {garmentCategoryFor(previewItem)}{previewItem.category ? ` · ${previewItem.category}` : ''}
              {previewItem.built ? ' · Built' : ' · Not built'}
            </small>
            <button type="button" className="picker-choose"
              onClick={() => choose(previewItem.value)}>Select garment</button>
          </> : <p className="ws-dim">No garment to preview.</p>}
        </aside>
      </div>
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
