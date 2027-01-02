import { useEffect, useMemo, useRef, useState } from 'react';
import { FitIcon } from './icons';
import {
  colorSpecs, nearestPaletteColorId,
  type GarmentMaterial, type PaletteColor,
} from './workspaceApi';
import { matchPhysicalColor } from './colorMatch';
import { hexToHsl, hslToHex, textOn, PopupCloseButton, PopupViewSwitch, type PopupView } from './PalettePickers';

/** Textile & Color Library for Fit Garment: five meaningful icons in
 * the fit-line (PlmFitIcons); clicking one opens its popup in the
 * shared picker template. Colour and fabric picks commit to the Fit
 * state immediately. Dyeing & finishing is a preview preference only
 * (no pipeline field yet). */

type WeightClassId = 'sheer' | 'light' | 'medium' | 'heavy';

/** Icon tabs under Fit Garment: COLOR combines cards 01 (Pantone) and
 * 02 (wheel & specs) into a single tab; each other tab maps to its card. */
const PLM_CARD_TABS = [
  { id: 'color', label: 'COLOR', icon: 'palette', section: '01' },
  { id: 'fibre', label: 'FIBER', icon: 'fibre', section: '03' },
  { id: 'construction', label: 'CONSTRUCTION', icon: 'weave', section: '04' },
  { id: 'weight', label: 'WEIGHT & DRAPE', icon: 'weight', section: '05' },
  { id: 'dye', label: 'DYEING', icon: 'dye', section: '06' },
] as const;
type PlmCardTab = (typeof PLM_CARD_TABS)[number]['id'];

/** Construction label per catalogue fabric (presentational mapping). */
const CONSTRUCTION_BY_FABRIC: Record<string, string> = {
  cotton: 'Plain Weave', denim: 'Twill / Denim', wool: 'Twill Weave', silk: 'Satin Weave',
  linen: 'Plain Weave', jersey: 'Single Jersey', fleece: 'French Terry', polyester: 'Plain Weave',
  leather: 'Grain Leather', satin: 'Satin', velvet: 'Pile Weave', chiffon: 'Plain Weave',
  crepe: 'Crepe Weave', tweed: 'Twill Weave', corduroy: 'Corduroy', canvas: 'Plain Weave',
  organza: 'Plain Weave',
};

/** CSS weave pattern class per catalogue fabric. */
const WEAVE_BY_FABRIC: Record<string, string> = {
  cotton: 'plain', denim: 'twill', wool: 'twill', silk: 'satin', linen: 'plain',
  jersey: 'knit', fleece: 'fleece', polyester: 'plain', leather: 'grain', satin: 'satin',
  velvet: 'fleece', chiffon: 'plain', crepe: 'plain', tweed: 'twill', corduroy: 'knit',
  canvas: 'plain', organza: 'plain',
};

/** Bending stiffness from the server cloth presets (garment/fabrics.py),
 * mirrored so the Weight & Drape panel can rank the catalogue fabrics. */
const BENDING_BY_FABRIC: Record<string, number> = {
  cotton: 0.5, denim: 6.0, wool: 2.5, silk: 0.08, linen: 1.0, jersey: 0.2, fleece: 1.5,
  polyester: 0.5, leather: 5.0, satin: 0.12, velvet: 1.8, chiffon: 0.03, crepe: 0.7,
  tweed: 3.0, corduroy: 1.6, canvas: 2.2, organza: 0.5,
};

const DYEING_OPTIONS = [
  { id: 'piece', label: 'Piece-Dyed', cls: 'dye-piece' },
  { id: 'yarn', label: 'Yarn-Dyed', cls: 'dye-yarn' },
  { id: 'garment', label: 'Garment-Dyed', cls: 'dye-garment' },
  { id: 'print', label: 'Rotary / Digital Print', cls: 'dye-print' },
  { id: 'mercerized', label: 'Mercerized', cls: 'dye-mercerized' },
  { id: 'enzyme', label: 'Enzyme Wash', cls: 'dye-enzyme' },
  { id: 'dwr', label: 'DWR (Water Repellent)', cls: 'dye-dwr' },
  { id: 'flame', label: 'Flame Retardant', cls: 'dye-flame' },
] as const;

const WEIGHT_CLASSES: { id: WeightClassId; label: string; range: string }[] = [
  { id: 'sheer', label: 'Sheer', range: '15 – 75 GSM' },
  { id: 'light', label: 'Light', range: '120 – 180 GSM' },
  { id: 'medium', label: 'Medium', range: '180 – 280 GSM' },
  { id: 'heavy', label: 'Heavy', range: '380 – 550+ GSM' },
];

function gsmMidpoint(m: GarmentMaterial): number | null {
  const nums = (m.weight_gsm ?? '').match(/\d+(?:\.\d+)?/g)?.map(Number) ?? [];
  if (!nums.length) return null;
  return nums.reduce((a, b) => a + b, 0) / nums.length;
}

function weightClassOf(m: GarmentMaterial): WeightClassId {
  if (m.id === 'leather' || /mm/.test(m.weight_gsm ?? '')) return 'heavy';
  const mid = gsmMidpoint(m);
  if (mid === null) return 'medium';
  if (mid < 90) return 'sheer';
  if (mid < 200) return 'light';
  if (mid < 330) return 'medium';
  return 'heavy';
}

/** Fibre components parsed from the chart fibre text: explicit percentages
 * become bars; unquantified components are listed without invented numbers. */
function fibreParts(fibre?: string): { label: string; pct: number | null }[] {
  const text = (fibre ?? '').trim();
  if (!text) return [];
  const pcts = [...text.matchAll(/(\d+(?:\.\d+)?)\s*%\s*([A-Za-z][A-Za-z /-]*?)(?=,|$|\d+%)/g)]
    .map(mm => ({ label: mm[2]!.trim(), pct: Number(mm[1]) }));
  if (pcts.length) return pcts;
  return text.split(/,|\bor\b|\bwith\b/i).map(s => s.trim()).filter(Boolean)
    .map(label => ({ label, pct: null }));
}

function drapeRank(drape?: string): { label: string; fraction: number } {
  const t = (drape ?? '').toLowerCase();
  if (/sheer|fluid/.test(t)) return { label: drape ?? '—', fraction: 0.85 };
  if (/soft/.test(t)) return { label: drape ?? '—', fraction: 0.65 };
  if (/crisp/.test(t)) return { label: drape ?? '—', fraction: 0.35 };
  if (/stiff|structured/.test(t)) return { label: drape ?? '—', fraction: 0.2 };
  return { label: drape ?? 'Not charted', fraction: 0.5 };
}

function stretchRank(stretch?: string): { label: string; fraction: number } {
  const t = (stretch ?? '').toLowerCase();
  if (!t) return { label: 'Not charted', fraction: 0.5 };
  if (t.includes('high')) return { label: stretch!, fraction: 0.85 };
  if (t.includes('medium')) return { label: stretch!, fraction: 0.55 };
  if (t.includes('low')) return { label: stretch!, fraction: 0.3 };
  if (t.includes('none')) return { label: stretch!, fraction: 0.05 };
  return { label: stretch!, fraction: 0.5 };
}

function Bar({ label, value, fraction }: { label: string; value: string; fraction: number }) {
  return <div className="plm-bar-row">
    <div className="plm-bar-head"><span>{label}</span><strong>{value}</strong></div>
    <div className="plm-bar-track" role="img" aria-label={`${label}: ${value}`}>
      <span style={{ width: `${Math.round(Math.min(1, Math.max(0, fraction)) * 100)}%` }} />
    </div>
  </div>;
}

/** Panel 02 wheel: drag the ring (or luminance) and release to pick the
 * nearest standard colourway; spec chips track the wheel colour. */
function PlmWheel({ colors, stagedHex, onStage }: {
  colors: PaletteColor[];
  stagedHex: string | null;
  onStage: (id: string) => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const [hueOverride, setHueOverride] = useState<number | null>(null);
  const [light, setLight] = useState(55);
  const base = stagedHex ? hexToHsl(stagedHex) : null;
  useEffect(() => {
    if (base) setLight(Math.min(80, Math.max(20, base.l)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stagedHex]);
  const hue = hueOverride ?? base?.h ?? 330;
  const sat = hueOverride === null && base ? Math.min(100, Math.max(20, base.s)) : 85;
  const displayHex = hslToHex(hue, sat, light);
  const specs = colorSpecs(displayHex);
  const hslDisp = hexToHsl(displayHex);
  const setFromPointer = (cx: number, cy: number) => {
    const el = wrapRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const dx = cx - (r.left + r.width / 2), dy = cy - (r.top + r.height / 2);
    setHueOverride(Math.round(((Math.atan2(dy, dx) * 180 / Math.PI) + 90 + 360) % 360));
  };
  const commit = () => {
    const id = nearestPaletteColorId(displayHex, colors);
    if (id) onStage(id);
    setHueOverride(null);
  };
  const chip = (label: string, value?: string) => <span className="plm-spec-chip" key={label}>
    <small>{label}</small><strong>{value ?? '—'}</strong>
  </span>;
  return <>
    <div className="plm-wheel-wrap-row">
      <div ref={wrapRef} className="plm-wheel-ring-wrap" tabIndex={0} role="slider"
        aria-label="Colour wheel — drag around the ring, release to pick the nearest standard colourway"
        aria-valuemin={0} aria-valuemax={360} aria-valuenow={Math.round(hue)}
        onPointerDown={e => { dragging.current = true; e.currentTarget.setPointerCapture(e.pointerId); setFromPointer(e.clientX, e.clientY); }}
        onPointerMove={e => { if (dragging.current) setFromPointer(e.clientX, e.clientY); }}
        onPointerUp={e => { dragging.current = false; setFromPointer(e.clientX, e.clientY); commit(); }}
        onKeyDown={e => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowUp') { e.preventDefault(); setHueOverride(h => ((h ?? hue) + 4) % 360); }
          if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') { e.preventDefault(); setHueOverride(h => ((h ?? hue) + 356) % 360); }
          if (e.key === 'Enter') { e.preventDefault(); commit(); }
        }}>
        <div className="plm-wheel-ring" aria-hidden="true" />
        <div className="plm-wheel-marker" style={{ transform: `rotate(${hue}deg)` }} aria-hidden="true"><span /></div>
        <div className="plm-wheel-centre" style={{
          background: `radial-gradient(circle at 35% 30%, ${displayHex}33, ${displayHex} 55%, #00000066)`,
          backgroundColor: displayHex,
        }} aria-hidden="true" />
      </div>
    </div>
    <div className="plm-spec-grid">
      {chip('HEX', specs?.hex.toUpperCase())}
      {chip('RGB', specs?.rgb)}
      {chip('CMYK', specs?.cmyk)}
      {chip('LAB', specs?.lab)}
      {chip('HSL', hslDisp ? `${Math.round(hslDisp.h)}°, ${Math.round(hslDisp.s)}%, ${Math.round(hslDisp.l)}%` : undefined)}
    </div>
    <label className="plm-luminance">Luminance: {Math.round(light)}%
      <input type="range" min={20} max={80} value={light} aria-label="Wheel luminance"
        style={{ backgroundImage: `linear-gradient(90deg,#101114,${hslToHex(hue, sat, 50)},#ffffff)` }}
        onChange={e => setLight(Number(e.target.value))} />
    </label>
  </>;
}

function CardIcon({ kind }: { kind: 'swatches' | 'wheel' | 'palette' | 'fibre' | 'weave' | 'weight' | 'dye' }) {
  if (kind === 'wheel') return <span className="plm-card-ic plm-card-ic-wheel" aria-hidden="true" />;
  const stroke = {
    fill: 'none', stroke: 'currentColor', strokeWidth: 1.7,
    strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const,
  };
  return <span className="plm-card-ic" aria-hidden="true">
    <svg viewBox="0 0 24 24" width="15" height="15">
      {kind === 'swatches' && <g {...stroke}>
        <rect x="7" y="6" width="10" height="13" rx="1.6" transform="rotate(-9 12 13)" />
        <rect x="7" y="6" width="10" height="13" rx="1.6" transform="rotate(9 12 13)" />
        <rect x="7.5" y="5.5" width="9" height="13" rx="1.6" />
        <circle cx="12" cy="16.5" r="1" fill="currentColor" stroke="none" />
      </g>}
      {kind === 'palette' && <g {...stroke}>
        <path d="M12 4a8 8 0 1 0 0 16c1 0 1.8-.7 1.8-1.7 0-.6-.5-.9-.5-1.5 0-.8.7-1.4 1.6-1.4h1.6a4 4 0 0 0 4-4C20.5 7.6 16.6 4 12 4Z" />
        <circle cx="8.4" cy="10" r=".9" fill="currentColor" stroke="none" />
        <circle cx="12.2" cy="8" r=".9" fill="currentColor" stroke="none" />
        <circle cx="15.8" cy="10.6" r=".9" fill="currentColor" stroke="none" />
        <path d="M15 16.8 18.6 9.6" />
      </g>}
      {kind === 'fibre' && <g {...stroke}>
        <path d="M7.2 18.2a3.6 3.6 0 0 1-.4-7.1 4.6 4.6 0 0 1 8.9-1.6A3.8 3.8 0 0 1 17 18.2z" />
        <path d="M8.5 21.2c2 1 5 1 7 0" />
      </g>}
      {kind === 'weave' && <g {...stroke}>
        <circle cx="6.5" cy="6.5" r="2.6" /><circle cx="6.5" cy="17.5" r="2.6" /><path d="M8.7 8.1 19 16.9M8.7 15.9 19 7.1" /><circle cx="12" cy="12" r=".9" fill="currentColor" stroke="none" />
      </g>}
      {kind === 'weight' && <g {...stroke}>
        <circle cx="4" cy="4.5" r="1.1" /><circle cx="20" cy="4.5" r="1.1" /><path d="M5.2 4.5h13.6" /><path d="M5 9c2.3 3 4.7 3 7 0s4.7-3 7 0" /><path d="M5 13.6c2.3 3 4.7 3 7 0s4.7-3 7 0" /><path d="M5 18.2c2.3 3 4.7 3 7 0s4.7-3 7 0" />
      </g>}
      {kind === 'dye' && <g {...stroke}>
        <path d="M11 3c1.3 1.6 2.2 2.8 2.2 4a2.2 2.2 0 0 1-4.4 0c0-1.2.9-2.4 2.2-4z" />
        <path d="M4.5 11h15l-1.2 8.2a2 2 0 0 1-2 1.8H7.7a2 2 0 0 1-2-1.8L4.5 11z" />
        <path d="M16.5 7.8c0-1 .8-1.2.8-2.2M19 8.4c0-1 .8-1.2.8-2.2" />
      </g>}
    </svg>
  </span>;
}

/** The active PLM tab panel, rendered directly under the fit-line (the
 * former plm-inline block is gone). COLOR combines cards 01+02. */
function PlmPanelBody({ colors, materials, colorValue, fabricValue,
  onColorChange, onFabricChange, loading, finishing, onFinishingChange,
  activeSection, onSelectSection, view, onViewChange, onClose }: {
  colors: PaletteColor[];
  materials: GarmentMaterial[];
  colorValue: string;
  fabricValue: string;
  onColorChange: (id: string) => void;
  onFabricChange: (id: string) => void;
  loading?: boolean;
  finishing: string;
  onFinishingChange: (id: string) => void;
  activeSection: string;
  onSelectSection: (section: string) => void;
  view: PopupView;
  onViewChange: (view: PopupView) => void;
  onClose?: () => void;
}) {
  const [chip, setChip] = useState<'all' | 'neutrals' | 'earth'>('all');
  const activeTab: PlmCardTab = activeSection === '03' ? 'fibre'
    : activeSection === '04' ? 'construction'
    : activeSection === '05' ? 'weight'
    : activeSection === '06' ? 'dye' : 'color';

  const selectedColour = colors.find(c => c.id === colorValue) ?? null;
  const selectedFabricRow = materials.find(m => m.id === fabricValue) ?? null;
  const selectedHex = selectedColour?.hex ?? null;

  const tcxById = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of colors) {
      try { map.set(c.id, matchPhysicalColor(c.hex).tcx.code); } catch { map.set(c.id, 'TCX'); }
    }
    return map;
  }, [colors]);

  const subsets = useMemo(() => {
    const scored = colors.flatMap(c => {
      const hsl = hexToHsl(c.hex);
      return hsl ? [{ c, hsl }] : [];
    });
    const neutrals = scored.filter(x => (x.c.family ?? '') === 'neutral' || x.hsl.s < 18)
      .sort((a, b) => b.hsl.l - a.hsl.l).map(x => x.c);
    const earth = [...scored].sort((a, b) => {
      const score = (x: typeof a) => ((x.c.family ?? '') === 'warm' ? 30 : (x.c.family ?? '') === 'neutral' ? 15 : 0)
        + (x.hsl.h >= 15 && x.hsl.h <= 55 ? 25 : x.hsl.h <= 15 || x.hsl.h >= 330 ? 10 : 0)
        + x.hsl.s * 0.3 - Math.abs(x.hsl.l - 50) * 0.2;
      return score(b) - score(a);
    }).slice(0, 9).map(x => x.c);
    return { neutrals, earth };
  }, [colors]);

  const byWeightClass = useMemo(() => {
    const map = new Map<WeightClassId, GarmentMaterial[]>();
    for (const wc of WEIGHT_CLASSES) map.set(wc.id, materials.filter(m => weightClassOf(m) === wc.id));
    return map;
  }, [materials]);

  const visibleSwatches = chip === 'neutrals' ? subsets.neutrals : chip === 'earth' ? subsets.earth : colors;
  const visibleMaterials = materials;

  const panelHead = (num: string, title: string, icon: 'swatches' | 'wheel' | 'fibre' | 'weave' | 'weight' | 'dye') =>
    <header className="plm-panel-head">
      <h3 className="plm-panel-title"><CardIcon kind={icon} />
        <span><span className="plm-panel-num">{num}.</span> {title}</span></h3>
      {activeSection === num ? <span className="plm-active-badge">ACTIVE</span> : null}
    </header>;

  const dyeingLabel = DYEING_OPTIONS.find(d => d.id === finishing)?.label ?? '';
  const bending = selectedFabricRow ? (BENDING_BY_FABRIC[selectedFabricRow.id] ?? null) : null;
  const bendingLabel = bending === null ? 'Not charted' : bending < 0.3 ? 'Low' : bending < 2 ? 'Medium' : 'Med-High';
  const bendingFraction = bending === null ? 0.5
    : Math.min(1, Math.max(0.04, (Math.log10(bending) + 1.6) / (Math.log10(6) + 1.6)));
  const drape = drapeRank(selectedFabricRow?.drape);
  const stretch = stretchRank(selectedFabricRow?.stretch);
  const fibreRows = fibreParts(selectedFabricRow?.fibre);

  return <div className="plm-tab-panel" role="tabpanel" data-view={view} aria-label="Textile and color library panel">
    <div className="pp-view-row"><span>VIEW</span><PopupViewSwitch view={view} onChange={onViewChange} />{onClose && <PopupCloseButton onClose={onClose} />}</div>
    {activeTab === 'color' && <div className="plm-tab-color">
      <section className={`plm-panel${activeSection === '01' ? ' is-active' : ''}`} aria-label="Pantone TCX TPX">
        {panelHead('01', 'PANTONE TCX / TPX', 'swatches')}
        <div className="plm-chip-row" role="group" aria-label="Palette filter">
          <button type="button" className={chip === 'neutrals' ? 'active' : ''} aria-pressed={chip === 'neutrals'}
            onClick={() => setChip('neutrals')}>NEUTRALS</button>
          <button type="button" className={chip === 'earth' ? 'active' : ''} aria-pressed={chip === 'earth'}
            onClick={() => setChip('earth')}>EARTH TONES</button>
          <button type="button" className={chip === 'all' ? 'active' : ''} aria-pressed={chip === 'all'}
            onClick={() => setChip('all')}>SEASONAL PALETTES F/W 2027</button>
        </div>
        <div className="plm-swatch-grid">
          {visibleSwatches.map(c => <button key={c.id} type="button"
            className={`plm-swatch${colorValue === c.id ? ' selected' : ''}`}
            aria-pressed={colorValue === c.id} title={`${c.name} · ${c.hex} · ${tcxById.get(c.id) ?? ''}`}
            onClick={() => { onColorChange(colorValue === c.id ? '' : c.id); onSelectSection('01'); }}>
            <span className="plm-swatch-block" style={{ backgroundColor: c.hex }} aria-hidden="true" />
            <small>{tcxById.get(c.id) ?? 'TCX'}</small>
          </button>)}
          {!visibleSwatches.length && <p className="plm-empty">{loading ? 'Loading colours…' : 'No colours available.'}</p>}
        </div>
        <p className="plm-panel-foot">{selectedColour
          ? `${selectedColour.name} · ${selectedColour.hex.toUpperCase()} · ${tcxById.get(selectedColour.id) ?? ''}`
          : 'Garment colour — tap a swatch again to clear'}</p>
      </section>

      <section className={`plm-panel${activeSection === '02' ? ' is-active' : ''}`} aria-label="Color wheel and specs">
        {panelHead('02', 'COLOR WHEEL & SPECS', 'wheel')}
        <PlmWheel colors={colors} stagedHex={selectedHex}
          onStage={id => { onColorChange(id); onSelectSection('02'); }} />
      </section>
    </div>}

    {activeTab === 'fibre' && <section className={`plm-panel${activeSection === '03' ? ' is-active' : ''}`} aria-label="Fiber content">
      {panelHead('03', 'FIBER CONTENT', 'fibre')}
      {selectedFabricRow ? <>
        <p className="plm-fibre-title">{selectedFabricRow.name}
          <small>{selectedFabricRow.fibre ?? 'Fibre not charted'}</small></p>
        <div className="plm-fibre-bars">
          {fibreRows.map((f, i) => f.pct !== null
            ? <div className="plm-bar-row" key={i}>
                <div className="plm-bar-head"><span>{f.label}</span><strong>{f.pct}%</strong></div>
                <div className="plm-bar-track" role="img" aria-label={`${f.label}: ${f.pct}%`}>
                  <span style={{ width: `${f.pct}%` }} /></div>
              </div>
            : <div className="plm-fibre-chip" key={i}><span>{f.label}</span><small>chart fibre</small></div>)}
        </div>
      </> : <p className="plm-empty">Pick a construction or material below to see its fibre content.</p>}
      <div className="plm-fibre-tiles">
        {materials.filter(m => m.id !== fabricValue).slice(0, 6).map(m =>
          <button key={m.id} type="button" className="plm-fibre-tile"
            title={`${m.name} · ${m.fibre ?? ''}`}
            onClick={() => { onFabricChange(m.id); onSelectSection('03'); }}>
            <span>{m.name}</span><small>{m.fibre ?? ''}</small>
          </button>)}
      </div>
      <p className="plm-panel-foot">{selectedFabricRow?.use ?? 'Fabric chart use notes appear here.'}</p>
    </section>}

    {activeTab === 'construction' && <section className={`plm-panel${activeSection === '04' ? ' is-active' : ''}`} aria-label="Construction and structure">
      {panelHead('04', 'CONSTRUCTION / STRUCTURE', 'weave')}
      <div className="plm-construction-grid">
        {visibleMaterials.map(m => <button key={m.id} type="button"
          className={`plm-construction-tile${fabricValue === m.id ? ' selected' : ''}`}
          style={{ backgroundColor: selectedHex ?? '#263146' }}
          aria-pressed={fabricValue === m.id}
          title={`${CONSTRUCTION_BY_FABRIC[m.id] ?? m.name} · ${m.name}`}
          onClick={() => { onFabricChange(fabricValue === m.id ? '' : m.id); onSelectSection('04'); }}>
          <span className={`plm-tile-pattern weave-${WEAVE_BY_FABRIC[m.id] ?? 'plain'}`} aria-hidden="true" />
          <span className="plm-tile-label" style={{ color: textOn(selectedHex ?? '#263146') }}>
            <strong>{CONSTRUCTION_BY_FABRIC[m.id] ?? m.name}</strong>
            <small>{m.name}{m.weight_gsm ? ` · ${m.weight_gsm} GSM` : ''}</small>
          </span>
        </button>)}
        {!visibleMaterials.length && <p className="plm-empty">No materials available.</p>}
      </div>
      <p className="plm-panel-foot">{selectedFabricRow
        ? `Selected: ${CONSTRUCTION_BY_FABRIC[selectedFabricRow.id] ?? selectedFabricRow.name} — ${selectedFabricRow.name}${selectedFabricRow.drape ? ` · ${selectedFabricRow.drape}` : ''}`
        : 'Selected: garment’s own fabric'}</p>
    </section>}

    {activeTab === 'weight' && <section className={`plm-panel${activeSection === '05' ? ' is-active' : ''}`} aria-label="Weight and drape">
      {panelHead('05', 'WEIGHT & DRAPE (GSM)', 'weight')}
      <div className="plm-weight-grid">
        {WEIGHT_CLASSES.map(wc => {
          const rows = byWeightClass.get(wc.id) ?? [];
          const selected = selectedFabricRow !== null && weightClassOf(selectedFabricRow) === wc.id;
          return <button key={wc.id} type="button"
            className={`plm-weight-tile${selected ? ' selected' : ''}`}
            aria-pressed={selected} disabled={!rows.length}
            title={rows.map(r => r.name).join(', ')}
            onClick={() => { if (rows[0]) onFabricChange(rows[0].id); onSelectSection('05'); }}>
            <span className="plm-weight-sheen" aria-hidden="true" />
            <strong>{wc.label}</strong><small>{wc.range}</small>
            <small className="plm-weight-count">{rows.length} fabric{rows.length === 1 ? '' : 's'}</small>
          </button>;
        })}
      </div>
      <div className="plm-bars">
        <Bar label="Drape" value={drape.label} fraction={drape.fraction} />
        <Bar label="Bending Stiffness" value={bendingLabel} fraction={bendingFraction} />
        <Bar label="Stretch" value={stretch.label} fraction={stretch.fraction} />
      </div>
      <p className="plm-panel-foot">Derived from the fabric chart{selectedFabricRow ? ` · ${selectedFabricRow.name}` : ''}.</p>
    </section>}

    {activeTab === 'dye' && <section className={`plm-panel${activeSection === '06' ? ' is-active' : ''}`} aria-label="Dyeing and finishing">
      {panelHead('06', 'DYEING & FINISHING', 'dye')}
      <div className="plm-dye-grid">
        {DYEING_OPTIONS.map(d => <button key={d.id} type="button"
          className={`plm-dye-tile ${d.cls}${finishing === d.id ? ' selected' : ''}`}
          aria-pressed={finishing === d.id}
          onClick={() => { onFinishingChange(finishing === d.id ? '' : d.id); onSelectSection('06'); }}>
          <strong>{d.label}</strong>
        </button>)}
      </div>
      <p className="plm-panel-foot">{dyeingLabel
        ? `Preview: ${dyeingLabel} (not sent to the pipeline yet)`
        : 'Preview only — the pipeline has no dyeing field yet.'}</p>
    </section>}
  </div>;
}

const PLM_TAB_META: Record<PlmCardTab, { title: string; sub: string }> = {
  color: { title: 'Color', sub: '01 Pantone TCX/TPX · 02 Color Wheel & Specs' },
  fibre: { title: 'Fiber Content', sub: 'Catalogue fibre for the selected fabric' },
  construction: { title: 'Construction / Structure', sub: 'Weave for the selected material' },
  weight: { title: 'Weight & Drape (GSM)', sub: 'Chart weight, drape and stiffness' },
  dye: { title: 'Dyeing & Finishing', sub: 'Preview only — not sent to the pipeline yet' },
};

/** The five PLM icons in the fit-line (after avatar + garment, before
 * wear/walk/generate). Clicking an icon opens a bare popup showing only
 * that tab's plm-tab section — no shell header/footer (COLOR combines
 * 01+02). Close with the × after the VIEW switch, Esc, or a backdrop
 * click. Once a tab holds a chosen value its fit-line icon takes the
 * accent colour (`.has-value`), so a made pick stays visible after the
 * popup closes. */
export function PlmFitIcons({ colors, materials, colorValue, fabricValue,
  onColorChange, onFabricChange, loading, finishing, onFinishingChange }: {
  colors: PaletteColor[];
  materials: GarmentMaterial[];
  colorValue: string;
  fabricValue: string;
  onColorChange: (id: string) => void;
  onFabricChange: (id: string) => void;
  loading?: boolean;
  finishing: string;
  onFinishingChange: (id: string) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const lastTrigger = useRef<HTMLButtonElement | null>(null);
  const [openTab, setOpenTab] = useState<PlmCardTab>('color');
  const [isOpen, setIsOpen] = useState(false);
  const [activeSection, setActiveSection] = useState('02');
  const [view, setView] = useState<PopupView>('gallery');
  const meta = PLM_TAB_META[openTab];
  const open = (id: PlmCardTab, section: string, el: HTMLButtonElement) => {
    lastTrigger.current = el;
    setOpenTab(id);
    setActiveSection(section);
    setIsOpen(true);
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) dlg.showModal();
  };
  // A tab "has a value" once its pick exists: COLOR holds the colourway,
  // FIBER/CONSTRUCTION/WEIGHT & DRAPE all rank the one chosen fabric,
  // DYEING holds the preview finishing pick.
  const hasValue = (id: PlmCardTab) => id === 'color' ? colorValue !== ''
    : id === 'dye' ? finishing !== '' : fabricValue !== '';
  return <>
    {PLM_CARD_TABS.map(t => <button key={t.id} type="button"
      className={`fit-icon-btn plm-fit-tab${hasValue(t.id) ? ' has-value' : ''}`} aria-haspopup="dialog"
      aria-pressed={isOpen && openTab === t.id}
      aria-label={t.id === 'color' ? 'COLOR — Pantone TCX/TPX + Color Wheel & Specs' : t.label}
      title={(t.id === 'color' ? 'COLOR — Pantone TCX/TPX + Color Wheel & Specs' : t.label)
        + (hasValue(t.id) ? ' · value selected' : '')}
      onClick={e => open(t.id, t.section, e.currentTarget)}>
      <CardIcon kind={t.icon} />
    </button>)}
    <dialog ref={dialogRef} className={`picker-dialog picker-popup-template plm-bare-dialog plm-bare-${openTab}`}
      aria-label={`Textile and color library — ${meta.title}`}
      onClose={() => { setIsOpen(false); lastTrigger.current?.focus(); }}
      onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
      <PlmPanelBody colors={colors} materials={materials}
        colorValue={colorValue} fabricValue={fabricValue}
        onColorChange={onColorChange} onFabricChange={onFabricChange}
        loading={loading} finishing={finishing} onFinishingChange={onFinishingChange}
        activeSection={activeSection} onSelectSection={setActiveSection}
        view={view} onViewChange={setView}
        onClose={() => dialogRef.current?.close()} />
    </dialog>
  </>;
}
