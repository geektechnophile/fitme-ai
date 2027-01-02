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

/** Hex -> HSL (0-360 / 0-100 / 0-100), for the board panels' categorising. */
function hexToHsl(hex: string): { h: number; s: number; l: number } | null {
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
function textOn(hex: string): string {
  const m = /^#?([0-9a-f]{6})$/i.exec((hex ?? '').trim());
  if (!m) return '#fff';
  const n = parseInt(m[1]!, 16);
  const lum = 0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
  return lum > 165 ? '#171a1f' : '#ffffff';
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

function BoardPanelHead({ title, sub, right }: { title: string; sub?: string; right?: ReactNode }) {
  return <header className="color-panel-head"><div><h3>{title}</h3>{sub && <small>{sub}</small>}</div>{right}</header>;
}

interface BoardPanelProps {
  items: PaletteColor[];
  value: string;
  previewId: string | null;
  onPreview: (id: string | null) => void;
  onChoose: (id: string) => void;
}

/** Strip panel (COLOR PALETTE / NEON): full-width colour bars, name left, hex right. */
function BoardStripPanel({ title, sub, items, value, previewId, onPreview, onChoose }: BoardPanelProps & { title: string; sub: string }) {
  return <section className="color-panel">
    <BoardPanelHead title={title} sub={sub} />
    <div className="color-panel-strip">
      {items.map(c => <button key={c.id} type="button"
        className={`color-strip-row${value === c.id ? ' selected' : ''}${previewId === c.id ? ' previewed' : ''}`}
        style={{ backgroundColor: c.hex, color: textOn(c.hex) }}
        aria-selected={value === c.id} title={`${c.name} · ${c.hex}`}
        onMouseEnter={() => onPreview(c.id)} onFocus={() => onPreview(c.id)}
        onClick={() => onChoose(c.id)}>
        <span>{c.name}</span><output>{c.hex.toUpperCase()}</output>
      </button>)}
      {!items.length && <p className="color-panel-empty">No colours</p>}
    </div>
  </section>;
}

/** Tile panel (PASTEL / JEWEL / EARTH): 2-column tiles; pastel labels sit under
 * the tile, jewel/earth labels inside it — as in the reference board. */
function BoardTilePanel({ title, sub, items, variant, value, previewId, onPreview, onChoose }: BoardPanelProps & { title: string; sub: string; variant: 'pastel' | 'jewel' | 'earth' }) {
  return <section className="color-panel">
    <BoardPanelHead title={title} sub={sub} />
    <div className={`color-panel-tiles ${variant}`}>
      {items.map(c => variant === 'pastel'
        ? <button key={c.id} type="button" className={`color-tile pastel${value === c.id ? ' selected' : ''}${previewId === c.id ? ' previewed' : ''}`}
            aria-selected={value === c.id} title={`${c.name} · ${c.hex}`}
            onMouseEnter={() => onPreview(c.id)} onFocus={() => onPreview(c.id)} onClick={() => onChoose(c.id)}>
            <span className="color-tile-swatch" style={{ backgroundColor: c.hex }} aria-hidden="true" />
            <small>{c.hex.toUpperCase()}</small>
          </button>
        : <button key={c.id} type="button" className={`color-tile ${variant}${value === c.id ? ' selected' : ''}${previewId === c.id ? ' previewed' : ''}`}
            style={{ backgroundColor: c.hex, color: textOn(c.hex) }}
            aria-selected={value === c.id} title={`${c.name} · ${c.hex}`}
            onMouseEnter={() => onPreview(c.id)} onFocus={() => onPreview(c.id)} onClick={() => onChoose(c.id)}>
            <span className="color-tile-name">{c.name}</span><small>{c.hex.toUpperCase()}</small>
          </button>)}
      {!items.length && <p className="color-panel-empty">No colours</p>}
    </div>
  </section>;
}

/** Monochrome panel: the neutral ramp, light at the top to dark at the bottom. */
function BoardMonoPanel({ items, value, previewId, onPreview, onChoose }: BoardPanelProps) {
  return <section className="color-panel">
    <BoardPanelHead title="MONOCHROME" sub="GREYSCALE RAMP" right={<small className="color-panel-range">#FFFFFF – #000000</small>} />
    <div className="color-panel-mono">
      {items.map(c => {
        const hsl = hexToHsl(c.hex);
        const pct = hsl ? Math.round(100 - hsl.l) : 0;
        return <button key={c.id} type="button"
          className={`color-mono-row${value === c.id ? ' selected' : ''}${previewId === c.id ? ' previewed' : ''}`}
          style={{ backgroundColor: c.hex, color: textOn(c.hex) }}
          aria-selected={value === c.id} title={`${c.name} · ${c.hex}`}
          onMouseEnter={() => onPreview(c.id)} onFocus={() => onPreview(c.id)} onClick={() => onChoose(c.id)}>
          <span>{c.name}</span>
          <span className="color-mono-meta"><strong>{pct}%</strong><small>{c.hex.toUpperCase()}</small></span>
        </button>;
      })}
      {!items.length && <p className="color-panel-empty">No neutrals</p>}
    </div>
  </section>;
}

/** Vertical spectrum/opacity slider: drag (or arrow keys); commit on release. */
function VerticalSlider({ label, fraction, trackStyle, onChange, onCommit }: {
  label: string;
  fraction: number;
  trackStyle: CSSProperties;
  onChange: (fraction: number) => void;
  onCommit: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const update = (clientY: number) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    onChange(Math.min(1, Math.max(0, 1 - (clientY - r.top) / r.height)));
  };
  const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
  return <div className="vslider-wrap">
    <div ref={ref} className="vslider" style={trackStyle} tabIndex={0} role="slider"
      aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(fraction * 100)}
      onPointerDown={e => { dragging.current = true; e.currentTarget.setPointerCapture(e.pointerId); update(e.clientY); }}
      onPointerMove={e => { if (dragging.current) update(e.clientY); }}
      onPointerUp={e => { dragging.current = false; update(e.clientY); onCommit(); }}
      onKeyDown={e => {
        if (e.key === 'ArrowUp' || e.key === 'ArrowRight') { e.preventDefault(); onChange(clamp01(fraction + 0.02)); onCommit(); }
        if (e.key === 'ArrowDown' || e.key === 'ArrowLeft') { e.preventDefault(); onChange(clamp01(fraction - 0.02)); onCommit(); }
      }}>
      <span className="vslider-thumb" style={{ bottom: `calc(${(fraction * 100).toFixed(1)}% - 10px)` }} aria-hidden="true" />
    </div>
    <small>{label}</small>
  </div>;
}

/** Wheel panel (HSL / #hex): drag around the ring to choose a hue; on release
 * it snaps to the nearest standard colourway the pipeline accepts. */
function BoardWheelPanel({ preview, colors, onChoose }: {
  preview: PaletteColor | null;
  colors: PaletteColor[];
  onChoose: (id: string) => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const start = preview ? hexToHsl(preview.hex) : null;
  const [hue, setHue] = useState(start?.h ?? 330);
  const [light, setLight] = useState(Math.min(75, Math.max(30, start?.l ?? 55)));
  const sat = 85;
  const displayHex = hslToHex(hue, sat, light);
  const setFromPointer = (cx: number, cy: number) => {
    const el = wrapRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const dx = cx - (r.left + r.width / 2), dy = cy - (r.top + r.height / 2);
    setHue(Math.round(((Math.atan2(dy, dx) * 180 / Math.PI) + 90 + 360) % 360));
  };
  const commit = () => {
    const id = nearestPaletteColorId(hslToHex(hue, sat, light), colors);
    if (id) onChoose(id);
  };
  return <section className="color-panel">
    <BoardPanelHead title={`HSL / ${displayHex.toUpperCase()}`} />
    <div className="color-wheel-board">
      <div ref={wrapRef} className="color-wheel-ring-wrap" tabIndex={0} role="slider"
        aria-label="Colour wheel — drag around the ring, release to snap to the nearest standard colourway"
        aria-valuemin={0} aria-valuemax={360} aria-valuenow={hue}
        onPointerDown={e => { dragging.current = true; e.currentTarget.setPointerCapture(e.pointerId); setFromPointer(e.clientX, e.clientY); }}
        onPointerMove={e => { if (dragging.current) setFromPointer(e.clientX, e.clientY); }}
        onPointerUp={e => { dragging.current = false; setFromPointer(e.clientX, e.clientY); commit(); }}
        onKeyDown={e => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowUp') { e.preventDefault(); setHue(h => (h + 4) % 360); }
          if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') { e.preventDefault(); setHue(h => (h + 356) % 360); }
          if (e.key === 'Enter') { e.preventDefault(); commit(); }
        }}>
        <div className="color-wheel-ring" aria-hidden="true" />
        <div className="color-wheel-marker" style={{ transform: `rotate(${hue}deg)` }} aria-hidden="true">
          <span style={{ backgroundColor: displayHex }} />
        </div>
        <div className="color-wheel-centre" style={{ backgroundColor: displayHex }} aria-hidden="true" />
      </div>
      <div className="color-wheel-spectrum" aria-hidden="true" />
      <label className="color-wheel-light-board">Luminance
        <input type="range" min={20} max={80} value={light} aria-label="Wheel luminance"
          style={{ backgroundImage: `linear-gradient(90deg,#101114,${hslToHex(hue, sat, 50)},#ffffff)` }}
          onChange={e => setLight(Number(e.target.value))} />
      </label>
    </div>
  </section>;
}

/** Picker panel (COLOR PICKER): vertical hue spectrum + opacity sliders;
 * releasing either snaps the blended colour to the nearest standard colourway. */
function BoardSpectrumPanel({ preview, colors, onChoose }: {
  preview: PaletteColor | null;
  colors: PaletteColor[];
  onChoose: (id: string) => void;
}) {
  const start = preview ? hexToHsl(preview.hex) : null;
  const [hue, setHue] = useState(start?.h ?? 330);
  const [opacity, setOpacity] = useState(1);
  const baseHex = hslToHex(hue, 90, 55);
  const displayHex = mixWithWhite(baseHex, opacity);
  const commit = () => {
    const id = nearestPaletteColorId(displayHex, colors);
    if (id) onChoose(id);
  };
  return <section className="color-panel">
    <BoardPanelHead title="COLOR PICKER" sub="Spectrum & Opacity"
      right={<span className="color-panel-dot" style={{ backgroundColor: displayHex }} aria-hidden="true" />} />
    <div className="color-spectrum-sliders">
      <VerticalSlider label="HUE" fraction={hue / 360}
        trackStyle={{ backgroundImage: 'linear-gradient(to top,#f00,#ff0,#0f0,#0ff,#00f,#f0f,#f00)' }}
        onChange={f => setHue(Math.min(359, Math.round(f * 360)))} onCommit={commit} />
      <VerticalSlider label="OPACITY" fraction={opacity}
        trackStyle={{
          backgroundImage: `linear-gradient(to top, rgba(255,255,255,0), ${baseHex}), repeating-conic-gradient(#c9ccd2 0% 25%, #ffffff 0% 50%)`,
          backgroundSize: '100% 100%, 12px 12px',
        }}
        onChange={setOpacity} onCommit={commit} />
    </div>
    <footer className="color-spectrum-foot">
      <span className="color-spectrum-swatch" style={{ backgroundColor: displayHex }} aria-hidden="true" />
      <span className="color-spectrum-read">HSL {hue}°, 90%, 55%<br />{displayHex.toUpperCase()} · {Math.round(opacity * 100)}%</span>
    </footer>
  </section>;
}

/** Compact physical-match line for the board footer (CIEDE2000 TCX + Coloro). */
function BoardPhysical({ hex }: { hex: string }) {
  let match: ReturnType<typeof matchPhysicalColor> | null = null;
  try { match = matchPhysicalColor(hex); } catch { match = null; }
  if (!match) return null;
  const seg = (label: string, m: PhysicalMatch) => <span className="color-board-phys-seg" key={label}>
    <span className="pm-swatch" style={{ backgroundColor: hex }} aria-hidden="true" />
    {label} {m.code} · {m.name} · ΔE00 {m.delta_e.toFixed(2)}
    <span className={`pm-chip pm-${m.approval_status}`}>{m.approval_status === 'auto_matched' ? 'Auto-matched' : 'Needs lab dip'}</span>
  </span>;
  return <span className="color-board-phys">{seg('TCX', match.tcx)}{seg('Coloro', match.coloro)}</span>;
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
  const previewSpecs = preview ? colorSpecs(preview.hex) : null;
  // Reference-board panels, categorised from the live palette catalogue:
  // every swatch is a real pipeline colourway (ids the backend accepts).
  const boardCats = useMemo(() => {
    const scored = colors.flatMap(c => {
      const hsl = hexToHsl(c.hex);
      return hsl ? [{ c, hsl }] : [];
    });
    const top = (score: (x: { c: PaletteColor; hsl: NonNullable<ReturnType<typeof hexToHsl>> }) => number, n: number) =>
      [...scored].sort((a, b) => score(b) - score(a)).slice(0, n).map(x => x.c);
    const strip = top(x => x.hsl.s * (1 - Math.abs(x.hsl.l - 55) / 70), 6)
      .sort((a, b) => (hexToHsl(a.hex)?.h ?? 0) - (hexToHsl(b.hex)?.h ?? 0));
    const pastel = top(x => x.hsl.l * 1.4 - x.hsl.s * 0.6, 6);
    const jewel = top(x => x.hsl.s - Math.abs(x.hsl.l - 38) * 0.9, 6);
    const earth = top(x => ((x.c.family ?? '') === 'warm' ? 30 : (x.c.family ?? '') === 'neutral' ? 18 : 0)
      + (x.hsl.h >= 15 && x.hsl.h <= 55 ? 25 : x.hsl.h <= 15 || x.hsl.h >= 330 ? 10 : 0)
      + x.hsl.s * 0.3 - Math.abs(x.hsl.l - 50) * 0.2, 6);
    const neon = top(x => x.hsl.s * (x.hsl.l >= 30 && x.hsl.l <= 75 ? 1 : 0.45), 5);
    const neutrals = scored.filter(x => (x.c.family ?? '') === 'neutral' || x.hsl.s < 18);
    const monoPool = neutrals.length >= 3 ? neutrals : [...scored].sort((a, b) => a.hsl.s - b.hsl.s).slice(0, 6);
    const mono = [...monoPool].sort((a, b) => b.hsl.l - a.hsl.l).slice(0, 6).map(x => x.c);
    return { strip, pastel, jewel, earth, neon, mono };
  }, [colors]);
  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn palette-trigger"
      aria-haspopup="dialog" aria-label={selected ? `Colour palette: ${selected.name}` : 'Choose colour palette'}
      title={loading ? 'Loading colour palette…' : selected ? `Colour: ${selected.name}` : 'Colour palette'}
      aria-pressed={selected ? 'true' : 'false'} onClick={open}>
      {selected
        ? <span className="palette-current-swatch" style={{ backgroundColor: selected.hex }} aria-hidden="true" />
        : <FitIcon name="palette" />}
    </button>
    <dialog ref={dialogRef} className="picker-dialog palette-dialog palette-screen-dialog color-fan-dialog color-board-dialog" aria-label="Colour palette"
      onClose={() => triggerRef.current?.focus()}
      onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
      <div key={openCount} className="color-board">
        <div className="color-board-fan">
          <ColourFan colors={colors} value={value} previewId={previewId}
            onPreview={setPreviewId} onChoose={choose} includeSpecs={false} pinwheel
            activeCard={activeCard} onActivateCard={setActiveCard} />
        </div>
        <div className="color-board-grid">
          <BoardWheelPanel preview={preview} colors={colors} onChoose={choose} />
          <BoardSpectrumPanel preview={preview} colors={colors} onChoose={choose} />
          <BoardStripPanel title="COLOR PALETTE" sub="SWATCH STRIP / #01" items={boardCats.strip}
            value={value} previewId={previewId} onPreview={setPreviewId} onChoose={choose} />
          <BoardTilePanel title="PASTEL PALETTE" sub="#PASTEL / 6 COLORS" variant="pastel" items={boardCats.pastel}
            value={value} previewId={previewId} onPreview={setPreviewId} onChoose={choose} />
          <BoardTilePanel title="JEWEL TONES" sub="COLOR PALETTE · 6 SWATCHES" variant="jewel" items={boardCats.jewel}
            value={value} previewId={previewId} onPreview={setPreviewId} onChoose={choose} />
          <BoardTilePanel title="EARTH TONES & NEUTRALS" sub="WARM PALETTE · COLLECTION 06" variant="earth" items={boardCats.earth}
            value={value} previewId={previewId} onPreview={setPreviewId} onChoose={choose} />
          <BoardStripPanel title="NEON / VIBRANT" sub="Vibrant Palette · 5 Colors" items={boardCats.neon}
            value={value} previewId={previewId} onPreview={setPreviewId} onChoose={choose} />
          <BoardMonoPanel items={boardCats.mono}
            value={value} previewId={previewId} onPreview={setPreviewId} onChoose={choose} />
        </div>
        <footer className="color-board-foot">
          <span className="color-board-foot-swatch" style={{ backgroundColor: preview?.hex ?? 'transparent' }} aria-hidden="true" />
          <span className="color-board-foot-name">{preview ? preview.name : 'Garment colour'}</span>
          {previewSpecs && preview && <span className="color-board-foot-specs">
            {previewSpecs.hex.toUpperCase()} · RGB {previewSpecs.rgb} · Lab {previewSpecs.lab}
          </span>}
          {preview && <BoardPhysical hex={preview.hex} />}
          <button type="button" className="color-board-clear" aria-selected={!value}
            onMouseEnter={() => setPreviewId(null)} onFocus={() => setPreviewId(null)}
            onClick={() => choose('')}>Garment colour</button>
        </footer>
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
