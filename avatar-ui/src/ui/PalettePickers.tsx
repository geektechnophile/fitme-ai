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

export function hslToHex(h: number, s: number, l: number): string {
  const sn = s / 100;
  const ln = l / 100;
  const k = (n: number) => (n + h / 30) % 12;
  const a = sn * Math.min(ln, 1 - ln);
  const f = (n: number) => ln - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  const to = (v: number) => Math.round(255 * v).toString(16).padStart(2, '0');
  return `#${to(f(0))}${to(f(8))}${to(f(4))}`;
}

/** Hex -> HSL (0-360 / 0-100 / 0-100), for the board panels' categorising. */
export function hexToHsl(hex: string): { h: number; s: number; l: number } | null {
  const m = /^#?([0-9a-f]{6})$/i.exec((hex ?? '').trim());
  if (!m) return null;
  const n = parseInt(m[1]!, 16);
  const r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  const l = (max + min) / 2;
  const sat = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
  let h = 0;
  if (d !== 0) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60;
    if (h < 0) h += 360;
  }
  return { h, s: sat * 100, l: l * 100 };
}

/** Blend a hex colour toward white by `alpha` (0 = white, 1 = the colour). */
function mixWithWhite(hex: string, alpha: number): string {
  const m = /^#?([0-9a-f]{6})$/i.exec((hex ?? '').trim());
  if (!m) return hex;
  const n = parseInt(m[1]!, 16);
  const ch = (v: number) => Math.round(v * alpha + 255 * (1 - alpha)).toString(16).padStart(2, '0');
  return `#${ch((n >> 16) & 255)}${ch((n >> 8) & 255)}${ch(n & 255)}`;
}

/** Readable text colour on a swatch: near-black on light colours, else white. */
export function textOn(hex: string): string {
  const m = /^#?([0-9a-f]{6})$/i.exec((hex ?? '').trim());
  if (!m) return '#fff';
  const n = parseInt(m[1]!, 16);
  const lum = 0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
  return lum > 165 ? '#171a1f' : '#ffffff';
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
