import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { FitIcon } from './icons';
import {
  colorSpecs, nearestPaletteColorId,
  type GarmentMaterial, type PaletteColor,
} from './workspaceApi';
import { matchPhysicalColor } from './colorMatch';
import { hexToHsl, hslToHex, textOn } from './PalettePickers';

/** Enterprise PLM — Textile & Color Library (Fit Garment): the unified
 * colour + material picker. Six panels around a stage preview, staged
 * locally until Apply Swatch / Sync to 3D Stage commits colour + fabric
 * to the Fit state; Export Tech Pack downloads the look JSON (palette
 * colourway + canonical colour spec + fabric chart row). Dyeing &
 * finishing is a preview preference only — the pipeline has no field
 * for it yet, so it is never sent with the fit. */

// Mirrors package.json "version" (importing the manifest would embed its
// dependency declarations in the Workspace chunk).
const APP_VERSION = '0.1.0';

type PlmTab = 'studio' | 'library' | 'techpack' | 'suppliers' | 'analytics';
type WeightClassId = 'sheer' | 'light' | 'medium' | 'heavy';

const PLM_TABS: { id: PlmTab; label: string }[] = [
  { id: 'studio', label: '3D STUDIO' },
  { id: 'library', label: 'COLOR & TEXTILE LIBRARY' },
  { id: 'techpack', label: 'TECH PACKS' },
  { id: 'suppliers', label: 'SUPPLIERS' },
  { id: 'analytics', label: 'ANALYTICS' },
];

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

/** Panel 02 wheel: drag the ring (or luminance) and release to stage the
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
        aria-label="Colour wheel — drag around the ring, release to stage the nearest standard colourway"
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

export function TextileLibraryPicker({ variant, colors, materials, colorValue, fabricValue,
  onColorChange, onFabricChange, loading, stageImageUrl, stageLabel }: {
  variant: 'colour' | 'fabric';
  colors: PaletteColor[];
  materials: GarmentMaterial[];
  colorValue: string;
  fabricValue: string;
  onColorChange: (id: string) => void;
  onFabricChange: (id: string) => void;
  loading?: boolean;
  stageImageUrl?: string | null;
  stageLabel?: string;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [openCount, setOpenCount] = useState(0);
  const [tab, setTab] = useState<PlmTab>('library');
  const [stagedColor, setStagedColor] = useState('');
  const [stagedFabric, setStagedFabric] = useState('');
  const [dyeing, setDyeing] = useState('');
  const [chip, setChip] = useState<'all' | 'neutrals' | 'earth'>('all');
  const [query, setQuery] = useState('');
  const [activeSection, setActiveSection] = useState('02');
  const [appliedAt, setAppliedAt] = useState<string | null>(null);

  const committedColour = colors.find(c => c.id === colorValue) ?? null;
  const committedFabric = materials.find(m => m.id === fabricValue) ?? null;
  const stagedColour = colors.find(c => c.id === stagedColor) ?? null;
  const stagedFabricRow = materials.find(m => m.id === stagedFabric) ?? null;
  const stagedHex = stagedColour?.hex ?? null;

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

  const q = query.trim().toLowerCase();
  const visibleSwatches = (chip === 'neutrals' ? subsets.neutrals : chip === 'earth' ? subsets.earth : colors)
    .filter(c => !q || c.name.toLowerCase().includes(q) || c.id.toLowerCase().includes(q)
      || c.hex.toLowerCase().includes(q) || (tcxById.get(c.id) ?? '').toLowerCase().includes(q));
  const visibleMaterials = materials.filter(m => !q || m.name.toLowerCase().includes(q)
    || m.id.toLowerCase().includes(q) || (m.fibre ?? '').toLowerCase().includes(q));

  const open = () => {
    const dlg = dialogRef.current;
    if (!dlg || dlg.open) return;
    setStagedColor(colorValue);
    setStagedFabric(fabricValue);
    setDyeing('');
    setChip('all');
    setQuery('');
    setTab('library');
    setActiveSection(variant === 'fabric' ? '04' : '02');
    setAppliedAt(null);
    setOpenCount(n => n + 1);
    dlg.showModal();
  };

  const apply = () => {
    onColorChange(stagedColor);
    onFabricChange(stagedFabric);
    setAppliedAt('Just now');
  };
  const sync = () => {
    apply();
    dialogRef.current?.close();
  };

  const buildTechPack = () => {
    let colourSpec: Record<string, unknown> | null = null;
    if (stagedColour) {
      try {
        const match = matchPhysicalColor(stagedColour.hex);
        colourSpec = {
          srgb_hex: stagedColour.hex.toLowerCase(),
          cie_lab: match.lab.map(v => Math.round(v * 10000) / 10000),
          physical_match: match.primary,
          matches: { tcx: match.tcx, coloro: match.coloro },
          approval_status: match.primary.approval_status,
        };
      } catch { colourSpec = null; }
    }
    return {
      app: 'fitme-ai',
      look: {
        ...(stagedColor ? { palette_id: stagedColor } : {}),
        ...(stagedFabric ? { fabric: stagedFabric } : {}),
      },
      colour: stagedColour ? {
        id: stagedColour.id, name: stagedColour.name, hex: stagedColour.hex,
        family: stagedColour.family ?? null, color_spec: colourSpec,
      } : null,
      fabric: stagedFabricRow ? {
        id: stagedFabricRow.id, name: stagedFabricRow.name, fibre: stagedFabricRow.fibre ?? null,
        weight_gsm: stagedFabricRow.weight_gsm ?? null, drape: stagedFabricRow.drape ?? null,
        stretch: stagedFabricRow.stretch ?? null, care: stagedFabricRow.care ?? null,
        use: stagedFabricRow.use ?? null,
        construction: CONSTRUCTION_BY_FABRIC[stagedFabricRow.id] ?? null,
      } : null,
      finishing_preview: dyeing || null,
    };
  };

  const exportTechPack = () => {
    const blob = new Blob([JSON.stringify(buildTechPack(), null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'tech-pack.json';
    a.click();
    URL.revokeObjectURL(url);
  };

  const stageColour = (id: string) => { setStagedColor(id); setActiveSection('01'); };

  const renderStage = (big: boolean) => <div className={`plm-stage${big ? ' big' : ''}`}
    style={{ '--plm-stage-color': stagedHex ?? '#37e0ff' } as CSSProperties}>
    <small className="plm-stage-caption">3D STAGE PREVIEW</small>
    {stageImageUrl
      ? <img className="plm-stage-img" src={stageImageUrl} alt={stageLabel ? `Avatar preview — ${stageLabel}` : 'Avatar preview'} />
      : <span className="plm-stage-silhouette" aria-hidden="true"><FitIcon name="male" /></span>}
    <div className="plm-podium" aria-hidden="true" />
    <div className="plm-stage-meta">
      <strong>{stageLabel ?? 'No garment selected yet'}</strong>
      <span>{stagedColour ? `${stagedColour.name} · ${stagedHex?.toUpperCase()}` : 'Garment colour'}{stagedFabricRow ? ` · ${stagedFabricRow.name}` : ''}</span>
    </div>
  </div>;

  const panelHead = (num: string, title: string, badge = false) => <header className="plm-panel-head">
    <h3><span className="plm-panel-num">{num}.</span> {title}</h3>
    {badge && activeSection === num ? <span className="plm-active-badge">ACTIVE SELECTION</span> : null}
  </header>;

  const dyeingLabel = DYEING_OPTIONS.find(d => d.id === dyeing)?.label ?? '';
  const bending = stagedFabricRow ? (BENDING_BY_FABRIC[stagedFabricRow.id] ?? null) : null;
  const bendingLabel = bending === null ? 'Not charted' : bending < 0.3 ? 'Low' : bending < 2 ? 'Medium' : 'Med-High';
  const bendingFraction = bending === null ? 0.5
    : Math.min(1, Math.max(0.04, (Math.log10(bending) + 1.6) / (Math.log10(6) + 1.6)));
  const drape = drapeRank(stagedFabricRow?.drape);
  const stretch = stretchRank(stagedFabricRow?.stretch);
  const fibreRows = fibreParts(stagedFabricRow?.fibre);

  return <>
    <button ref={triggerRef} type="button" className="fit-icon-btn palette-trigger"
      aria-haspopup="dialog"
      aria-label={variant === 'colour'
        ? (committedColour ? `Colour & textile library: ${committedColour.name}` : 'Open colour & textile library')
        : (committedFabric ? `Colour & textile library (material): ${committedFabric.name}` : 'Open colour & textile library — materials')}
      title={variant === 'colour'
        ? (loading ? 'Loading colour palette…' : committedColour ? `Colour: ${committedColour.name}` : 'Colour & textile library')
        : committedFabric ? `Material: ${committedFabric.name}` : 'Colour & textile library — materials'}
      aria-pressed={variant === 'colour' ? Boolean(committedColour) : Boolean(committedFabric)}
      onClick={open}>
      {variant === 'colour'
        ? (committedColour
          ? <span className="palette-current-swatch" style={{ backgroundColor: committedColour.hex }} aria-hidden="true" />
          : <FitIcon name="palette" />)
        : <FitIcon name="fabric" />}
    </button>
    <dialog ref={dialogRef} className="picker-dialog plm-dialog" aria-label="Enterprise PLM — Textile & Color Library"
      onClose={() => triggerRef.current?.focus()}
      onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
      <div key={openCount} className="plm">
        <header className="plm-head">
          <div className="plm-brand">
            <span className="plm-logo" aria-hidden="true"><FitIcon name="library" /></span>
            <div>
              <h2>ENTERPRISE PLM / TEXTILE &amp; COLOR LIBRARY</h2>
              <small>Workspace › F/W 2027 Collection › Textile Lab › Fit Garment</small>
            </div>
          </div>
          <div className="plm-head-right">
            <span className={`plm-pill${loading ? ' loading' : ''}`}><i aria-hidden="true" />Stage: {loading ? 'Connecting…' : 'Connected'}</span>
            <span className="plm-version">Version {APP_VERSION}</span>
            <label className="plm-search">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
              <input value={query} placeholder="Search materials, pantone codes..."
                aria-label="Search materials and pantone codes"
                onChange={e => setQuery(e.target.value)} />
            </label>
            <span className="plm-admin"><FitIcon name="user" /> Admin</span>
          </div>
        </header>
        <nav className="plm-tabs" role="tablist" aria-label="Textile library sections">
          {PLM_TABS.map(t => <button key={t.id} type="button" role="tab"
            aria-selected={tab === t.id} className={tab === t.id ? 'active' : ''}
            onClick={() => setTab(t.id)}>{t.label}</button>)}
        </nav>

        {tab === 'studio' && <div className="plm-studio-tab">
          {renderStage(true)}
          <div className="plm-studio-summary">
            <span><strong>Colour:</strong> {stagedColour ? `${stagedColour.name} · ${stagedColour.hex.toUpperCase()}` : 'Garment colour'}</span>
            <span><strong>Material:</strong> {stagedFabricRow ? `${stagedFabricRow.name}${stagedFabricRow.weight_gsm ? ` · ${stagedFabricRow.weight_gsm} GSM` : ''}` : 'Garment fabric'}</span>
            <span><strong>Finishing:</strong> {dyeingLabel || 'None selected (preview)'}</span>
          </div>
        </div>}

        {tab === 'library' && <>
          {renderStage(false)}
          <div className="plm-panels">
            <section className={`plm-panel${activeSection === '01' ? ' is-active' : ''}`} aria-label="Pantone TCX TPX">
              {panelHead('01', 'PANTONE TCX / TPX', true)}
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
                  className={`plm-swatch${stagedColor === c.id ? ' selected' : ''}`}
                  aria-pressed={stagedColor === c.id} title={`${c.name} · ${c.hex} · ${tcxById.get(c.id) ?? ''}`}
                  onClick={() => stageColour(stagedColor === c.id ? '' : c.id)}>
                  <span className="plm-swatch-block" style={{ backgroundColor: c.hex }} aria-hidden="true" />
                  <small>{tcxById.get(c.id) ?? 'TCX'}</small>
                </button>)}
                {!visibleSwatches.length && <p className="plm-empty">{loading ? 'Loading colours…' : 'No colours match.'}</p>}
              </div>
              <p className="plm-panel-foot">{stagedColour
                ? `${stagedColour.name} · ${stagedColour.hex.toUpperCase()} · ${tcxById.get(stagedColour.id) ?? ''}`
                : 'Garment colour — tap a swatch again to clear'}</p>
            </section>

            <section className={`plm-panel${activeSection === '02' ? ' is-active' : ''}`} aria-label="Color wheel and specs">
              {panelHead('02', 'COLOR WHEEL & SPECS')}
              <PlmWheel colors={colors} stagedHex={stagedHex}
                onStage={id => { setStagedColor(id); setActiveSection('02'); }} />
            </section>

            <section className={`plm-panel${activeSection === '03' ? ' is-active' : ''}`} aria-label="Fiber content">
              {panelHead('03', 'FIBER CONTENT')}
              {stagedFabricRow ? <>
                <p className="plm-fibre-title">{stagedFabricRow.name}
                  <small>{stagedFabricRow.fibre ?? 'Fibre not charted'}</small></p>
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
                {materials.filter(m => m.id !== stagedFabric).slice(0, 6).map(m =>
                  <button key={m.id} type="button" className="plm-fibre-tile"
                    title={`${m.name} · ${m.fibre ?? ''}`}
                    onClick={() => { setStagedFabric(m.id); setActiveSection('03'); }}>
                    <span>{m.name}</span><small>{m.fibre ?? ''}</small>
                  </button>)}
              </div>
              <p className="plm-panel-foot">{stagedFabricRow?.use ?? 'Fabric chart use notes appear here.'}</p>
            </section>

            <section className={`plm-panel${activeSection === '04' ? ' is-active' : ''}`} aria-label="Construction and structure">
              {panelHead('04', 'CONSTRUCTION / STRUCTURE', true)}
              <div className="plm-construction-grid">
                {visibleMaterials.map(m => <button key={m.id} type="button"
                  className={`plm-construction-tile${stagedFabric === m.id ? ' selected' : ''}`}
                  style={{ backgroundColor: stagedHex ?? '#263146' }}
                  aria-pressed={stagedFabric === m.id}
                  title={`${CONSTRUCTION_BY_FABRIC[m.id] ?? m.name} · ${m.name}`}
                  onClick={() => { setStagedFabric(stagedFabric === m.id ? '' : m.id); setActiveSection('04'); }}>
                  <span className={`plm-tile-pattern weave-${WEAVE_BY_FABRIC[m.id] ?? 'plain'}`} aria-hidden="true" />
                  <span className="plm-tile-label" style={{ color: textOn(stagedHex ?? '#263146') }}>
                    <strong>{CONSTRUCTION_BY_FABRIC[m.id] ?? m.name}</strong>
                    <small>{m.name}{m.weight_gsm ? ` · ${m.weight_gsm} GSM` : ''}</small>
                  </span>
                </button>)}
                {!visibleMaterials.length && <p className="plm-empty">No materials match.</p>}
              </div>
              <p className="plm-panel-foot">{stagedFabricRow
                ? `Selected: ${CONSTRUCTION_BY_FABRIC[stagedFabricRow.id] ?? stagedFabricRow.name} — ${stagedFabricRow.name}${stagedFabricRow.drape ? ` · ${stagedFabricRow.drape}` : ''}`
                : 'Selected: garment’s own fabric'}</p>
            </section>

            <section className={`plm-panel${activeSection === '05' ? ' is-active' : ''}`} aria-label="Weight and drape">
              {panelHead('05', 'WEIGHT & DRAPE (GSM)')}
              <div className="plm-weight-grid">
                {WEIGHT_CLASSES.map(wc => {
                  const rows = byWeightClass.get(wc.id) ?? [];
                  const selected = stagedFabricRow !== null && weightClassOf(stagedFabricRow) === wc.id;
                  return <button key={wc.id} type="button"
                    className={`plm-weight-tile${selected ? ' selected' : ''}`}
                    aria-pressed={selected} disabled={!rows.length}
                    title={rows.map(r => r.name).join(', ')}
                    onClick={() => { if (rows[0]) setStagedFabric(rows[0].id); setActiveSection('05'); }}>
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
              <p className="plm-panel-foot">Derived from the fabric chart{stagedFabricRow ? ` · ${stagedFabricRow.name}` : ''}.</p>
            </section>

            <section className={`plm-panel${activeSection === '06' ? ' is-active' : ''}`} aria-label="Dyeing and finishing">
              {panelHead('06', 'DYEING & FINISHING')}
              <div className="plm-dye-grid">
                {DYEING_OPTIONS.map(d => <button key={d.id} type="button"
                  className={`plm-dye-tile ${d.cls}${dyeing === d.id ? ' selected' : ''}`}
                  aria-pressed={dyeing === d.id}
                  onClick={() => { setDyeing(dyeing === d.id ? '' : d.id); setActiveSection('06'); }}>
                  <strong>{d.label}</strong>
                </button>)}
              </div>
              <p className="plm-panel-foot">{dyeingLabel
                ? `Preview: ${dyeingLabel} (not sent to the pipeline yet)`
                : 'Preview only — the pipeline has no dyeing field yet.'}</p>
            </section>
          </div>
        </>}

        {tab === 'techpack' && <div className="plm-techpack">
          <div className="plm-tech-cards">
            <div className="plm-tech-card">
              <h3>Colourway</h3>
              {stagedColour ? <>
                <span className="plm-tech-swatch" style={{ backgroundColor: stagedColour.hex }} aria-hidden="true" />
                <p><strong>{stagedColour.name}</strong> · {stagedColour.hex.toUpperCase()}</p>
                <p>{tcxById.get(stagedColour.id) ?? ''}{stagedColour.family ? ` · ${stagedColour.family}` : ''}</p>
              </> : <p>Garment colour (no palette colourway staged).</p>}
            </div>
            <div className="plm-tech-card">
              <h3>Material</h3>
              {stagedFabricRow ? <>
                <p><strong>{stagedFabricRow.name}</strong>{stagedFabricRow.weight_gsm ? ` · ${stagedFabricRow.weight_gsm} GSM` : ''}</p>
                <p>{stagedFabricRow.fibre ?? ''}</p>
                <p>Drape: {stagedFabricRow.drape ?? '—'} · Stretch: {stagedFabricRow.stretch ?? '—'}</p>
                <p>{stagedFabricRow.care ?? ''}</p>
              </> : <p>Garment’s own fabric (no material staged).</p>}
            </div>
          </div>
          <pre className="plm-tech-json" aria-label="Tech pack JSON preview">{JSON.stringify(buildTechPack(), null, 2)}</pre>
        </div>}

        {tab === 'suppliers' && <div className="plm-suppliers">
          <p className="plm-tab-note">Catalogue fibre sources from the fabric chart (GET /v1/palette).</p>
          <div className="plm-supplier-rows">
            {visibleMaterials.map(m => <div className="plm-supplier-row" key={m.id}>
              <strong>{m.name}</strong>
              <span>{m.fibre ?? '—'}</span>
              <span>{m.weight_gsm ? `${m.weight_gsm} GSM` : '—'}</span>
              <small>{m.use ?? ''}</small>
            </div>)}
            {!visibleMaterials.length && <p className="plm-empty">No materials match.</p>}
          </div>
        </div>}

        {tab === 'analytics' && <div className="plm-analytics">
          <div className="plm-stat-grid">
            <span><strong>{colors.length}</strong><small>Palette colourways</small></span>
            <span><strong>{materials.length}</strong><small>Catalogue fabrics</small></span>
            <span><strong>{subsets.neutrals.length}</strong><small>Neutrals</small></span>
            <span><strong>{new Set(colors.map(c => (c.family ?? '').trim()).filter(Boolean)).size}</strong><small>Colour families</small></span>
          </div>
          <div className="plm-analytics-cols">
            <div>
              <h3>Colour families</h3>
              {[...colors.reduce((map, c) => map.set((c.family ?? '').trim() || 'Unsorted', (map.get((c.family ?? '').trim() || 'Unsorted') ?? 0) + 1), new Map<string, number>())]
                .sort((a, b) => b[1] - a[1]).map(([fam, n]) =>
                  <Bar key={fam} label={fam} value={String(n)} fraction={colors.length ? n / colors.length : 0} />)}
            </div>
            <div>
              <h3>Fabrics by weight class</h3>
              {WEIGHT_CLASSES.map(wc => {
                const n = byWeightClass.get(wc.id)?.length ?? 0;
                return <Bar key={wc.id} label={wc.label} value={String(n)}
                  fraction={materials.length ? n / materials.length : 0} />;
              })}
            </div>
          </div>
        </div>}

        <footer className="plm-foot">
          <span className="plm-active-summary">Active: <strong>{stagedColour?.name ?? 'Garment colour'}</strong>
            {' · '}{stagedFabricRow?.name ?? 'Garment fabric'}
            {stagedFabricRow?.weight_gsm ? ` | ${stagedFabricRow.weight_gsm}${/mm/.test(stagedFabricRow.weight_gsm) ? '' : ' GSM'}` : ''}
            {dyeingLabel ? ` | ${dyeingLabel}` : ''} | 100% Traceable</span>
          <div className="plm-foot-actions">
            <button type="button" className="plm-btn apply" onClick={apply}>✓ Apply Swatch</button>
            <button type="button" className="plm-btn ghost" onClick={exportTechPack}>Export Tech Pack</button>
            <button type="button" className="plm-btn sync" onClick={sync}>Sync to 3D Stage</button>
          </div>
          <span className="plm-sync-state">{appliedAt ? `Synced to Stage (${appliedAt})` : 'Staging — Apply Swatch to commit'}</span>
        </footer>
      </div>
      {!colors.length && !materials.length && <p className="picker-empty">{loading
        ? 'Loading colours & materials…'
        : 'No colours or materials loaded — the palette service is unreachable right now.'}</p>}
    </dialog>
  </>;
}
