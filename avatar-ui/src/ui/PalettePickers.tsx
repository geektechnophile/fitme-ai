import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { FitIcon } from './icons';
import {
  colorSpecs, filterGalleryByMaterial, GARMENT_CATEGORIES, garmentCategoryFor,
  nearestPaletteColorId,
  type GalleryItem, type GarmentMaterial, type PaletteColor,
} from './workspaceApi';
import { matchPhysicalColor, type PhysicalMatch } from './colorMatch';

/** Fit picker screens (Upgrade-style popups, honeycomb card animations):
 * - Colour screen: a fanned deck of colour-family cards + a specs card
 *   (HEX/RGB/CMYK/Lab) with a hue wheel that snaps to the nearest
 *   standard colourway the pipeline accepts.
 * - Garment studio screen: dual-fan layout — colour fan (left), live 3D
 *   stage (centre, tinted by the chosen colourway), garment category
 *   fan (right). Hovering a card brings it forward; siblings arc away.
 * - Material screen: backend fabric chart with live wardrobe counts.
 * CSS: .fan-* / .fit-studio* / .specs-* in styles.css. */

interface FanCardDef {
  id: string;
  title: string;
  meta?: string;
  content: ReactNode;
}

function FanDeck({ cards, activeId, onActivate, ariaLabel, stayInPlace, pinwheel }: {
  cards: FanCardDef[];
  activeId: string;
  onActivate: (id: string) => void;
  ariaLabel: string;
  /** Keep every card at its fanned position: the hovered/selected card
   * is highlighted where the cursor is (siblings lightly blurred)
   * instead of travelling to the middle of the deck. */
  stayInPlace?: boolean;
  /** Half-circle fan: every card is pinned at the same left-bottom
   * corner and spread at 20 degree steps; on (re)mount the cards sweep
   * from pointing-right out to their slots left-to-right, and
   * non-selected cards take a light blur. */
  pinwheel?: boolean;
}) {
  const activeIdx = Math.max(0, cards.findIndex(c => c.id === activeId));
  // Slow deck: a card only comes forward after the pointer dwells on it
  // briefly, so sweeping across the fan does not spin it card-by-card
  // under the cursor while the user aims for a choice. Click and keyboard
  // focus still activate immediately.
  const hoverTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(hoverTimer.current), []);
  const scheduleActivate = (id: string) => {
    window.clearTimeout(hoverTimer.current);
    hoverTimer.current = window.setTimeout(() => onActivate(id), 340);
  };
  const cancelHover = () => window.clearTimeout(hoverTimer.current);
  const pinAngles = pinwheel ? cards.map((_, i) => {
    const span = (cards.length - 1) * 20;
    const first = span <= 160 ? span / 2 : 80;
    return Math.max(-80, first - i * 20);
  }) : [];
  const pivotX = pinwheel
    ? Math.ceil(Math.max(0, ...pinAngles.map(a => Math.abs(Math.sin((a * Math.PI) / 180)))) * 360) + 16
    : 0;
  return <div className={`fan-deck${pinwheel ? ' pinwheel' : ''}`} role="tablist" aria-label={ariaLabel}
    style={pinwheel ? { '--fan-pivot-x': `${pivotX}px` } as CSSProperties : undefined}>
    {cards.map((card, i) => {
      const offset = i - activeIdx;
      const dist = Math.abs(offset);
      return <div key={card.id} role="tab" tabIndex={0} aria-selected={offset === 0}
        aria-label={card.title}
        className={`fan-card${offset === 0 ? ' active' : ''}`}
        style={pinwheel ? {
          '--fan-rot': `${pinAngles[i]}deg`,
          '--fan-dx': '0px',
          '--fan-dy': '0px',
          '--fan-sc': '1',
          '--fan-i': String(i),
          zIndex: offset === 0 ? 100 : 10 + i,
          opacity: 1,
          pointerEvents: 'auto',
          ...(offset !== 0 ? { filter: 'blur(2px)' } : {}),
        } as CSSProperties : {
          '--fan-rot': `${(stayInPlace ? i - (cards.length - 1) / 2 : offset) * 7}deg`,
          '--fan-dx': `${(stayInPlace ? i - (cards.length - 1) / 2 : offset) * 58}px`,
          '--fan-dy': `${(stayInPlace ? Math.abs(i - (cards.length - 1) / 2) : dist) * 16}px`,
          '--fan-sc': `${1 - (stayInPlace ? Math.abs(i - (cards.length - 1) / 2) : dist) * 0.05}`,
          zIndex: offset === 0 ? 100 : 100 - Math.round(Math.abs(i - (cards.length - 1) / 2)),
          opacity: stayInPlace ? 1 : dist > 3 ? 0 : 1,
          pointerEvents: stayInPlace ? 'auto' : dist > 3 ? 'none' : 'auto',
          ...(stayInPlace && offset !== 0 ? { filter: 'blur(1.5px)' } : {}),
        } as CSSProperties}
        onMouseEnter={() => scheduleActivate(card.id)}
        onMouseLeave={cancelHover}
        onFocus={() => onActivate(card.id)}
        onClick={() => onActivate(card.id)}>
        <div className="fan-card-head"><span>{card.title}</span>{card.meta && <output>{card.meta}</output>}</div>
        <div className="fan-card-body">{card.content}</div>
      </div>;
    })}
  </div>;
}

function hslToHex(h: number, s: number, l: number): string {
  const sn = s / 100;
  const ln = l / 100;
  const k = (n: number) => (n + h / 30) % 12;
  const a = sn * Math.min(ln, 1 - ln);
  const f = (n: number) => ln - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  const to = (v: number) => Math.round(255 * v).toString(16).padStart(2, '0');
  return `#${to(f(0))}${to(f(8))}${to(f(4))}`;
}

/** Hue wheel: drag to pick any shade; on release it snaps to the nearest
 * standard palette colourway (by Lab distance) and selects it. */
function ColorWheelSnap({ colors, onPick }: {
  colors: PaletteColor[];
  onPick: (id: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const [light, setLight] = useState(50);
  const [display, setDisplay] = useState<string | null>(null);
  const pick = (cx: number, cy: number, commit: boolean) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const dx = cx - (r.left + r.width / 2);
    const dy = cy - (r.top + r.height / 2);
    const sat = Math.min(1, Math.hypot(dx, dy) / (r.width / 2));
    const hue = ((Math.atan2(dy, dx) * 180 / Math.PI) + 360) % 360;
    const hex = hslToHex(hue, sat * 100, light);
    setDisplay(hex);
    if (commit) {
      const id = nearestPaletteColorId(hex, colors);
      if (id) onPick(id);
    }
  };
  return <div className="color-wheel-wrap">
    <div ref={ref} className="color-wheel" tabIndex={0} role="slider"
      aria-label="Colour wheel — release to snap to the nearest standard colourway"
      onPointerDown={e => {
        dragging.current = true;
        (e.target as HTMLElement).setPointerCapture(e.pointerId);
        pick(e.clientX, e.clientY, false);
      }}
      onPointerMove={e => { if (dragging.current) pick(e.clientX, e.clientY, false); }}
      onPointerUp={e => { dragging.current = false; pick(e.clientX, e.clientY, true); }} />
    <label className="color-wheel-light">Luminance
      <input type="range" min={15} max={85} value={light} aria-label="Wheel luminance"
        onChange={e => setLight(Number(e.target.value))} />
    </label>
    {display && <small className="color-wheel-hex">{display} → nearest standard colour</small>}
  </div>;
}

interface ColourGroup { key: string; label: string; items: PaletteColor[] }

function groupColors(colors: PaletteColor[]): ColourGroup[] {
  const map = new Map<string, PaletteColor[]>();
  for (const c of colors) {
    const key = (c.family ?? '').trim() || '__all';
    const arr = map.get(key) ?? [];
    arr.push(c);
    map.set(key, arr);
  }
  return [...map.entries()].map(([key, items]) => ({
    key, label: key === '__all' ? 'Enterprise colourways' : key, items,
  }));
}

/** Digital-to-physical match rows (CIEDE2000): the nearest Pantone TCX
 * and Coloro swatches for the previewed screen colour, gated at
 * Delta E00 > 2.0 -> needs_lab_dip. */
function PhysicalSpecRows({ hex }: { hex: string }) {
  let match: ReturnType<typeof matchPhysicalColor> | null = null;
  try { match = matchPhysicalColor(hex); } catch { match = null; }
  if (!match) return null;
  const row = (label: string, m: PhysicalMatch) => <div className="specs-row specs-physical" key={label}>
    <dt>{label}</dt>
    <dd><span className="pm-swatch" style={{ backgroundColor: hex }} aria-hidden="true" />
      {m.code} · {m.name} · ΔE00 {m.delta_e.toFixed(2)}
      <span className={`pm-chip pm-${m.approval_status}`}>
        {m.approval_status === 'auto_matched' ? 'Auto-matched' : 'Needs lab dip'}
      </span>
    </dd>
  </div>;
  return <>{row('Physical TCX', match.tcx)}{row('Physical Coloro', match.coloro)}</>;
}

function specsContent(preview: PaletteColor | null) {
  const specs = preview ? colorSpecs(preview.hex) : null;
  const pantone = preview && typeof (preview as { pantone?: unknown }).pantone === 'string'
    ? String((preview as { pantone?: unknown }).pantone) : '';
  if (!preview || !specs) {
    return <p className="ws-dim">Hover or tap a colour to see its specifications.</p>;
  }
  return <>
    <div className="specs-swatch" style={{ backgroundColor: preview.hex }} aria-hidden="true" />
    <p className="specs-name">{preview.name}</p>
    <dl className="specs-list">
      <div className="specs-row"><dt>Hex</dt><dd>{specs.hex}</dd></div>
      <div className="specs-row"><dt>RGB</dt><dd>{specs.rgb}</dd></div>
      <div className="specs-row"><dt>CMYK</dt><dd>{specs.cmyk}</dd></div>
      <div className="specs-row"><dt>Lab</dt><dd>{specs.lab}</dd></div>
      {pantone && <div className="specs-row"><dt>Pantone</dt><dd>{pantone}</dd></div>}
      <PhysicalSpecRows hex={preview.hex} />
      {preview.family && <div className="specs-row"><dt>Family</dt><dd>{preview.family}</dd></div>}
    </dl>
  </>;
}

/** Left fan: garment-colour clear card + one card per colour family
 * (+ optional specs/wheel card). Shared by the colour screen and the
 * garment studio. */
function ColourFan({ colors, value, previewId, onPreview, onChoose, includeSpecs, activeCard, onActivateCard, pinwheel }: {
  colors: PaletteColor[];
  value: string;
  previewId: string | null;
  onPreview: (id: string | null) => void;
  onChoose: (id: string) => void;
  includeSpecs: boolean;
  activeCard: string;
  onActivateCard: (id: string) => void;
  pinwheel?: boolean;
}) {
  const groups = useMemo(() => groupColors(colors), [colors]);
  const preview = colors.find(c => c.id === previewId) ?? colors.find(c => c.id === value) ?? null;
  const cards: FanCardDef[] = [
    {
      id: '__clear', title: 'Garment colour', meta: 'keep',
      content: <button type="button" className={`fan-clear${value ? '' : ' selected'}`}
        aria-selected={!value}
        onMouseEnter={() => onPreview(null)} onFocus={() => onPreview(null)}
        onClick={() => onChoose('')}>
        <span className="palette-swatch palette-swatch-clear" aria-hidden="true" />
        <span className="palette-choice-name">Garment colour</span>
        <small>keep the garment’s own colour</small>
      </button>,
    },
    ...groups.map(group => ({
      id: group.key, title: group.label, meta: String(group.items.length),
      content: <div className="fan-swatches" role="listbox" aria-label={`${group.label} colourways`}>
        {group.items.map((c, i) => (
          <button key={c.id} type="button"
            className={`fan-swatch${value === c.id ? ' selected' : ''}${preview?.id === c.id ? ' previewed' : ''}`}
            aria-selected={value === c.id} style={{ animationDelay: `${i * 35}ms` }}
            title={`${c.name} · ${c.hex}`}
            onMouseEnter={() => onPreview(c.id)} onFocus={() => onPreview(c.id)}
            onClick={() => onChoose(c.id)}>
            <span className="palette-swatch" style={{ backgroundColor: c.hex }} aria-hidden="true" />
            <span className="fan-swatch-name">{c.name}</span>
          </button>
        ))}
      </div>,
    })),
  ];
  if (includeSpecs) {
    cards.push({
      id: '__specs', title: 'Colour specs', meta: 'HEX·RGB',
      content: <div className="fan-specs">
        {specsContent(preview)}
        <ColorWheelSnap colors={colors} onPick={id => { onPreview(id); onChoose(id); }} />
      </div>,
    });
  }
  return <FanDeck cards={cards} activeId={activeCard} onActivate={onActivateCard} pinwheel={pinwheel}
    ariaLabel="Colour families" />;
}

export function ColorPalettePicker({ colors, value, onChange, loading }: {
  colors: PaletteColor[];
  value: string;
  onChange: (value: string) => void;
  loading?: boolean;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [activeCard, setActiveCard] = useState<string>('__clear');
  const [openCount, setOpenCount] = useState(0);
  const selected = colors.find(c => c.id === value);
  const preview = colors.find(c => c.id === previewId) ?? selected ?? null;
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) {
      setPreviewId(value || null);
      setActiveCard(value ? ((selected?.family ?? '').trim() || '__all') : '__clear');
      setOpenCount(n => n + 1);
      dlg.showModal();
    }
  };
  const choose = (id: string) => { onChange(id); dialogRef.current?.close(); };
  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn palette-trigger"
      aria-haspopup="dialog" aria-label={selected ? `Colour palette: ${selected.name}` : 'Choose colour palette'}
      title={loading ? 'Loading colour palette…' : selected ? `Colour: ${selected.name}` : 'Colour palette'}
      aria-pressed={selected ? 'true' : 'false'} onClick={open}>
      {selected
        ? <span className="palette-current-swatch" style={{ backgroundColor: selected.hex }} aria-hidden="true" />
        : <FitIcon name="palette" />}
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-dialog palette-screen-dialog color-fan-dialog" aria-label="Colour palette"
      onClose={() => triggerRef.current?.focus()}
      onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
      <div className="color-screen-fan">
        <ColourFan key={openCount} colors={colors} value={value} previewId={previewId}
          onPreview={setPreviewId} onChoose={choose} includeSpecs pinwheel
          activeCard={activeCard} onActivateCard={setActiveCard} />
      </div>
      {!colors.length && <p className="picker-empty">{loading
        ? 'Loading colours…'
        : 'No colours loaded — the palette service is unreachable right now.'}</p>}
    </dialog>
  </>;
}

export interface GarmentTileItem {
  value: string;
  label: string;
  name: string;
  imageUrl?: string | null;
  glbUrl?: string | null;
  category?: string;
  built?: boolean;
}

function garmentInitials(label: string): string {
  const words = label.split(/[^A-Za-z0-9]+/).filter(Boolean);
  const first = words[0]?.[0] ?? '?';
  const second = words[1]?.[0] ?? '';
  return (first + second).toUpperCase();
}

/** Fit garment studio screen (dual-fan reference pattern): colour fan on
 * the left, garment category fan on the right, live 3D stage in the
 * centre — the selected garment's GLB tinted by the chosen colourway, or
 * its preview image when no 3D model is recorded. Picking a garment or
 * colour updates the stage immediately; Done (or the stage's Select
 * button) confirms and closes. */
export function GarmentPicker({ ariaLabel = 'Choose garment', items, value, onChange, emptyText, disabled, triggerIcon, colors = [], colorValue = '', onColorChange, matches, ednaSources }: {
  ariaLabel?: string;
  items: GarmentTileItem[];
  value: string;
  onChange: (value: string) => void;
  emptyText: string;
  disabled?: boolean;
  triggerIcon?: ReactNode;
  colors?: PaletteColor[];
  colorValue?: string;
  onColorChange?: (value: string) => void;
  /** Edna's wardrobe matches for the selected avatar (age + sex/gender
   * asked to Edna/RAG): outfit values + why each matches. Shown as the
   * fan's first card, "Edna's picks". */
  matches?: { value: string; reason?: string }[];
  ednaSources?: { slug: string; heading: string }[];
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [activeCat, setActiveCat] = useState<string>('All');
  const [previewValue, setPreviewValue] = useState<string | null>(null);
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
  const previewItem = items.find(i => i.value === previewValue) ?? selectedItem ?? items[0] ?? null;
  const open = () => {
    const dlg = dialogRef.current;
    if (!dlg || dlg.open || items.length === 0) return;
    setActiveCat(matches?.length ? '__edna'
      : selectedItem ? garmentCategoryFor(selectedItem) : 'All');
    setPreviewValue(value || null);
    dlg.showModal();
  };
  const chooseGarment = (v: string) => { onChange(v); setPreviewValue(v); dialogRef.current?.close(); };
  const garmentRows = (list: GarmentTileItem[]) => <div className="fan-rows">
    {list.map(item => (
      <button key={item.value} type="button"
        className={`garment-row${value === item.value ? ' selected' : ''}${previewItem?.value === item.value ? ' previewed' : ''}`}
        aria-selected={value === item.value} title={item.label}
        onMouseEnter={() => setPreviewValue(item.value)}
        onFocus={() => setPreviewValue(item.value)}
        onClick={() => chooseGarment(item.value)}>
        <span className="garment-row-thumb">
          {item.imageUrl ? <img src={item.imageUrl} alt="" loading="lazy" /> : garmentInitials(item.name)}
        </span>
        <span className="garment-row-name">{item.name}</span>
        <output className={item.built ? '' : 'not-built'}>{item.built ? '3D' : '—'}</output>
      </button>
    ))}
    {!list.length && <p className="picker-empty">{emptyText}</p>}
  </div>;
  const ednaCard: FanCardDef | null = matches?.length ? {
    id: '__edna', title: "Edna's picks", meta: String(matches.length),
    content: <div className="fan-rows">
      {matches.map(m => {
        const item = items.find(i => i.value === m.value);
        if (!item) return null;
        return <button key={item.value} type="button"
          className={`garment-row${value === item.value ? ' selected' : ''}${previewItem?.value === item.value ? ' previewed' : ''}`}
          aria-selected={value === item.value} title={item.label}
          onMouseEnter={() => setPreviewValue(item.value)}
          onFocus={() => setPreviewValue(item.value)}
          onClick={() => chooseGarment(item.value)}>
          <span className="garment-row-thumb">
            {item.imageUrl ? <img src={item.imageUrl} alt="" loading="lazy" /> : garmentInitials(item.name)}
          </span>
          <span className="garment-row-text">
            <span className="garment-row-name">{item.name}</span>
            {m.reason && <small className="wardrobe-reason">{m.reason}</small>}
          </span>
          <output className={item.built ? '' : 'not-built'}>{item.built ? '3D' : '—'}</output>
        </button>;
      })}
      {ednaSources?.length ? <p className="ws-dim wardrobe-edna-src">
        Edna sources: {ednaSources.map(x => x.heading || x.slug).filter(Boolean).join(' · ')}
      </p> : null}
    </div>,
  } : null;
  const garmentCards: FanCardDef[] = [
    ...(ednaCard ? [ednaCard] : []),
    { id: 'All', title: 'All garments', meta: String(items.length), content: garmentRows(items) },
    ...cats.map(cat => ({
      id: cat, title: cat, meta: String(counts.get(cat)),
      content: garmentRows(items.filter(i => garmentCategoryFor(i) === cat)),
    })),
  ];
  return <>
    <button ref={triggerRef} type="button"
      className={triggerIcon ? 'fit-icon-btn picker-icon-trigger' : 'picker-trigger'} aria-haspopup="dialog"
      aria-label={triggerIcon && selectedItem ? `${ariaLabel}: ${selectedItem.label}` : ariaLabel}
      aria-pressed={triggerIcon ? (selectedItem ? 'true' : 'false') : undefined}
      disabled={disabled || items.length === 0}
      title={triggerIcon ? (selectedItem?.label ?? emptyText) : items.length ? 'Open garment studio' : emptyText}
      onClick={open}>
      {triggerIcon ?? (selectedItem ? selectedItem.label : items.length ? 'Browse garments  ›' : emptyText)}
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-screen-dialog" aria-label={ariaLabel}
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      <FanDeck cards={garmentCards} activeId={activeCat} onActivate={setActiveCat}
        ariaLabel="Garment categories" />
    </dialog>
  </>;
}

/** Fabric fan-deck (CLO-style material library): one fanned card per
 * catalogue fabric with its fibre, weight, drape, stretch, care and use
 * plus the live wardrobe count; the chosen fabric rides the fit as
 * look.fabric. */
export function GarmentPalettePicker({ materials, items, value, onChange }: {
  materials: GarmentMaterial[];
  items: GalleryItem[];
  value: string;
  onChange: (value: string) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [activeCard, setActiveCard] = useState<string>('__all');
  const selected = materials.find(m => m.id === value);
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) {
      setActiveCard(value || '__all');
      dlg.showModal();
    }
  };
  const choose = (id: string) => { onChange(id); dialogRef.current?.close(); };
  const specRow = (dt: string, dd?: string) => dd
    ? <div className="specs-row" key={dt}><dt>{dt}</dt><dd>{dd}</dd></div> : null;
  const cards: FanCardDef[] = [
    {
      id: '__all', title: 'All materials', meta: `${items.length} in wardrobe`,
      content: <div className="fabric-card-body">
        <p>Each garment keeps its own fabric.</p>
        <button type="button" className="picker-choose" onClick={() => choose('')}>
          Use all materials
        </button>
      </div>,
    },
    ...materials.map(m => ({
      id: m.id,
      title: m.name,
      meta: String(m.weight_gsm ?? ''),
      content: <div className="fabric-card-body">
        <dl className="specs-list">
          {specRow('Fibre', m.fibre)}
          {specRow('Weight', m.weight_gsm ? `${m.weight_gsm} gsm` : undefined)}
          {specRow('Drape', m.drape)}
          {specRow('Stretch', m.stretch)}
          {specRow('Care', m.care)}
          {specRow('Use', m.use)}
          <div className="specs-row"><dt>Wardrobe</dt><dd>{filterGalleryByMaterial(items, m.id).length} garments</dd></div>
        </dl>
        <button type="button" className="picker-choose" onClick={() => choose(m.id)}>
          {value === m.id ? 'Selected · ' : ''}Use {m.name}
        </button>
      </div>,
    })),
  ];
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
      <FanDeck cards={cards} activeId={activeCard} onActivate={setActiveCard}
        ariaLabel="Garment materials" />
    </dialog>
  </>;
}

export interface AvatarFanItem {
  value: string;
  label: string;
  imageUrl?: string | null;
}

/** Avatar selection as a fan-deck (same pattern as colour/material/
 * wardrobe): the trigger shows the picked avatar's thumb; the popup is
 * only the deck — one fanned card per saved avatar with its summary,
 * a Use button, and a per-avatar delete. ``openSignal`` increments bump
 * after a fresh build to pop the deck open on the new avatar. */
export function AvatarFanPicker({ items, value, onChange, onDeleteItem, onDeleteAll, emptyText, disabled, openSignal }: {
  items: AvatarFanItem[];
  value: string;
  onChange: (value: string) => void;
  onDeleteItem?: (id: string) => void;
  onDeleteAll?: () => void;
  emptyText: string;
  disabled?: boolean;
  openSignal?: number;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [activeCard, setActiveCard] = useState<string>('');
  const selected = items.find(i => i.value === value) ?? null;
  const open = () => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open && items.length) {
      setActiveCard(value || items[0]!.value);
      dlg.showModal();
    }
  };
  useEffect(() => {
    if (openSignal) open();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openSignal]);
  const choose = (id: string) => { onChange(id); dialogRef.current?.close(); };
  const cards: FanCardDef[] = items.map(item => {
    const bits = item.label.split(' · ');
    return {
      id: item.value,
      title: bits[0] ?? item.value,
      meta: bits.slice(1).join(' · '),
      content: <div className="avatar-card-body">
        {item.imageUrl
          ? <img className="avatar-card-thumb" src={item.imageUrl} alt="" loading="lazy" />
          : <span className="avatar-card-thumb avatar-card-initials" aria-hidden="true"><FitIcon name="user" /></span>}
        <p className="avatar-card-label">{item.label}</p>
        <div className="avatar-card-actions">
          <button type="button" className="picker-choose" onClick={() => choose(item.value)}>
            {value === item.value ? 'Selected · ' : ''}Use avatar
          </button>
          {onDeleteItem && <button type="button" className="avatar-delete-btn"
            aria-label={`Delete avatar ${item.value}`} title={`Delete avatar ${item.value}`}
            onClick={() => onDeleteItem(item.value)}><FitIcon name="trash" /></button>}
        </div>
      </div>,
    };
  });
  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn picker-icon-trigger"
      aria-haspopup="dialog"
      aria-label={selected ? `Choose avatar: ${selected.label}` : 'Choose avatar'}
      aria-pressed={selected ? 'true' : 'false'}
      disabled={disabled || items.length === 0}
      title={selected?.label ?? emptyText} onClick={open}>
      {selected?.imageUrl
        ? <span className="avatar-current-thumb" aria-hidden="true"><img src={selected.imageUrl} alt="" /></span>
        : <FitIcon name="user" />}
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-screen-dialog" aria-label="Choose avatar"
      onClose={() => triggerRef.current?.focus()}>
      <button type="button" className="picker-close" aria-label="Close"
        onClick={() => dialogRef.current?.close()}>×</button>
      {items.length
        ? <FanDeck cards={cards} activeId={activeCard} onActivate={setActiveCard} ariaLabel="Avatars" />
        : <p className="picker-empty">{emptyText}</p>}
      {onDeleteAll && items.length > 1 &&
        <button type="button" className="avatar-delete-all" onClick={onDeleteAll}>Delete all avatars</button>}
    </dialog>
  </>;
}
