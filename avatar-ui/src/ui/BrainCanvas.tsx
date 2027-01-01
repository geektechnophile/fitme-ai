import { useEffect, useRef } from 'react';

/** Brain Cells — neural cylinder (Studio/Brain route).
 *
 * Ported from the retired standalone `client/brain.html`: a dependency-free
 * 2D-canvas lattice (no WebGL, no Three.js). Clicking a cell lights it and
 * its 9 nearest grid neighbours in neon red and sends a glow wave outward;
 * clicking empty space lets the selection fade. Geometry, colours and
 * motion match the original page; sizing now follows the container (the
 * shell pane) instead of the whole window. */

interface Cell { x: number; y: number; z: number; ph: number; rev: number }

const R = 1.8;        // cylinder radius (world units)
const HH = 3.6;       // cylinder height
const RR = R + 0.22;  // glass-lid radius (a touch wider than the mesh)
const CAM_Z = 6.5;    // camera distance from the origin
const NR = 80, NC = 176;
const GS = 64;
const WAVE_RADIUS_FRAC = 0.05;
const WAVE_SPEED = 0.8;
const WAVE_BAND = 0.07;
const TAU = Math.PI * 2;
const NEON = 'rgba(0,255,214,0.95)';
const NEON_GLOW = 'rgba(0,255,214,0.9)';

const noise = (i: number, j: number) => {
  const s = Math.sin(i * 12.9898 + j * 78.233) * 43758.5453;
  return (s - Math.floor(s)) * 2 - 1;
};

function makeGlowSprite(stops: Array<[number, string]>): HTMLCanvasElement {
  const sprite = document.createElement('canvas');
  sprite.width = GS;
  sprite.height = GS;
  const g = sprite.getContext('2d')!;
  const grad = g.createRadialGradient(GS / 2, GS / 2, 0, GS / 2, GS / 2, GS / 2);
  for (const [off, colour] of stops) grad.addColorStop(off, colour);
  g.fillStyle = grad;
  g.fillRect(0, 0, GS, GS);
  return sprite;
}

export function BrainCanvas() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const cv = canvasRef.current;
    if (!cv) return;
    const ctx = cv.getContext('2d');
    if (!ctx) return;

    let W = 0, H = 0, cx = 0, cy = 0, focal = 0, minDim = 0;
    let raf = 0;
    let rot = 0;
    let last = performance.now();

    function resize() {
      const rect = cv!.getBoundingClientRect();
      const dpr = Math.min(globalThis.devicePixelRatio || 1, 2);
      W = Math.max(1, rect.width);
      H = Math.max(1, rect.height);
      cv!.width = Math.round(W * dpr);
      cv!.height = Math.round(H * dpr);
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
      cx = W / 2;
      cy = H / 2;
      minDim = Math.min(W, H);
      focal = minDim * 1.25;
    }

    // brain-cell mesh: a cylindrical lattice of nodes + connecting edges
    const cells: Cell[] = [];
    for (let i = 0; i < NR; i++) {
      const yt = -HH / 2 + (i / (NR - 1)) * HH;
      for (let j = 0; j < NC; j++) {
        const a = (j / NC) * Math.PI * 2;
        const r = R * (1 + 0.07 * noise(i, j));
        const y = yt + 0.05 * noise(i + 9, j);
        cells.push({ x: r * Math.cos(a), y, z: r * Math.sin(a),
                     ph: noise(i, j + 3) * 3.14, rev: 0 });
      }
    }
    const edges: Array<[number, number]> = [];
    for (let i = 0; i < NR; i++) {
      for (let j = 0; j < NC; j++) {
        const k = i * NC + j;
        edges.push([k, i * NC + ((j + 1) % NC)]);
        if (i + 1 < NR) edges.push([k, (i + 1) * NC + j]);
      }
    }

    const END_COUNT = 3 + Math.floor(Math.random() * 4);
    const pool = cells.map((_, i) => i);
    const endpoints: Cell[] = [];
    for (let k = 0; k < END_COUNT && pool.length; k++) {
      const idx = pool.splice(Math.floor(Math.random() * pool.length), 1)[0]!;
      const c = cells[idx]!;
      endpoints.push({ x: c.x, y: c.y, z: c.z, ph: Math.random() * 6.28, rev: 0 });
    }

    interface Projected { sx: number; sy: number; depth: number; k: number }
    function project(x: number, y: number, z: number, angle: number): Projected | null {
      const c = Math.cos(angle), s = Math.sin(angle);
      const xr = x * c + z * s;
      const zr = -x * s + z * c;
      const depth = CAM_Z - zr;
      if (depth <= 0.01) return null;
      const k = focal / depth;
      return { sx: cx + xr * k, sy: cy - y * k, depth, k };
    }

    const glowSprite = makeGlowSprite([
      [0.0, 'rgba(255,255,255,1)'], [0.22, 'rgba(160,225,255,0.85)'],
      [0.55, 'rgba(90,150,255,0.35)'], [1.0, 'rgba(60,110,255,0)'],
    ]);
    const neonSprite = makeGlowSprite([
      [0.0, 'rgba(255,255,255,1)'], [0.22, 'rgba(255,180,170,0.95)'],
      [0.55, 'rgba(255,40,60,0.55)'], [1.0, 'rgba(255,0,30,0)'],
    ]);

    const wave = { active: false, t: 0, x: 0, y: 0 };
    const click = { idx: -1 };

    function sendWave(clientX: number, clientY: number) {
      const r = cv!.getBoundingClientRect();
      wave.x = clientX - r.left;
      wave.y = clientY - r.top;
      wave.active = true;
      wave.t = 0;
    }
    function findNearestCell(sx: number, sy: number): number {
      let best = -1;
      let bestD = (0.18 * minDim) ** 2;
      for (let i = 0; i < cells.length; i++) {
        const p = project(cells[i]!.x, cells[i]!.y, cells[i]!.z, rot);
        if (!p) continue;
        const d = (p.sx - sx) ** 2 + (p.sy - sy) ** 2;
        if (d < bestD) { bestD = d; best = i; }
      }
      return best;
    }
    function selectAt(clientX: number, clientY: number) {
      const r = cv!.getBoundingClientRect();
      click.idx = findNearestCell(clientX - r.left, clientY - r.top);
    }
    function gridDist(i1: number, j1: number, i2: number, j2: number): number {
      const dr = Math.abs(i1 - i2);
      const dc = Math.min(Math.abs(j1 - j2), NC - Math.abs(j1 - j2));
      return dr + dc;
    }
    function nearestTen(idx: number): number[] {
      const i = Math.floor(idx / NC), j = idx % NC;
      const out: Array<[number, number]> = [];
      for (let k = 0; k < cells.length; k++) {
        if (out.length >= 10) break;
        out.push([gridDist(i, j, Math.floor(k / NC), k % NC), k]);
      }
      out.sort((a, b) => a[0] - b[0]);
      return out.slice(0, 10).map(o => o[1]);
    }
    function updateReveal(projected: Array<{ i: number }>, selIdx: number) {
      const highlight = selIdx >= 0 ? new Set(nearestTen(selIdx)) : new Set<number>();
      for (const { i } of projected) {
        const c = cells[i]!;
        const target = highlight.has(i) ? 1 : 0;
        c.rev += (target - c.rev) * 0.18;
        if (Math.abs(c.rev - target) < 0.001) c.rev = target;
      }
    }

    function drawLid(y: number, t: number) {
      const N = 96;
      const pts: Projected[] = [];
      for (let i = 0; i < N; i++) {
        const a = (i / N) * TAU;
        const p = project(RR * Math.cos(a), y, RR * Math.sin(a), rot);
        if (p) pts.push(p);
      }
      if (pts.length < 2) return;
      const cp = project(0, y, 0, rot);
      const ccx = cp ? cp.sx : cx;
      const ccy = cp ? cp.sy : cy;
      const lidR = Math.max(1, RR * focal / CAM_Z);
      ctx!.globalCompositeOperation = 'source-over';
      ctx!.beginPath();
      ctx!.moveTo(pts[0]!.sx, pts[0]!.sy);
      for (const p of pts) ctx!.lineTo(p.sx, p.sy);
      ctx!.closePath();
      const grad = ctx!.createRadialGradient(ccx, ccy, 0, ccx, ccy, lidR);
      grad.addColorStop(0.0, 'rgba(130,190,255,0.10)');
      grad.addColorStop(0.7, 'rgba(80,140,220,0.18)');
      grad.addColorStop(1.0, 'rgba(60,110,200,0.28)');
      ctx!.fillStyle = grad;
      ctx!.fill();
      ctx!.globalCompositeOperation = 'lighter';
      ctx!.beginPath();
      ctx!.ellipse(ccx, ccy, lidR * 0.55, lidR * 0.22, 0, 0, TAU);
      ctx!.fillStyle = 'rgba(180,225,255,0.06)';
      ctx!.fill();
      ctx!.lineWidth = 2.6;
      ctx!.strokeStyle = NEON;
      ctx!.shadowColor = NEON_GLOW;
      ctx!.shadowBlur = 16 + 4 * Math.sin(t * 2.4);
      ctx!.beginPath();
      ctx!.moveTo(pts[0]!.sx, pts[0]!.sy);
      for (const p of pts) ctx!.lineTo(p.sx, p.sy);
      ctx!.closePath();
      ctx!.stroke();
      ctx!.shadowBlur = 0;
      ctx!.globalCompositeOperation = 'source-over';
    }

    function frame(now: number) {
      const dt = Math.min(60, now - last);
      last = now;
      const t = now / 1000;
      const spin = 0.55 + 0.2 * Math.sin(t * 0.8);
      rot += dt * 0.001 * spin * (1 / 2);

      ctx!.fillStyle = '#000';
      ctx!.fillRect(0, 0, W, H);

      if (wave.active) wave.t += dt / 1000;
      const waveR0 = WAVE_RADIUS_FRAC * minDim;
      const waveR = waveR0 + wave.t * WAVE_SPEED * minDim;
      const band = WAVE_BAND * minDim;

      ctx!.globalCompositeOperation = 'lighter';
      ctx!.lineWidth = 1;
      ctx!.strokeStyle = 'rgba(255,40,60,0.45)';
      ctx!.beginPath();
      for (const [a, b] of edges) {
        const ra = cells[a]!.rev, rb = cells[b]!.rev;
        if (ra < 0.02 || rb < 0.02) continue;
        const pa = project(cells[a]!.x, cells[a]!.y, cells[a]!.z, rot);
        const pb = project(cells[b]!.x, cells[b]!.y, cells[b]!.z, rot);
        if (pa && pb) {
          ctx!.globalAlpha = Math.min(ra, rb) * 0.6;
          ctx!.moveTo(pa.sx, pa.sy);
          ctx!.lineTo(pb.sx, pb.sy);
        }
      }
      ctx!.globalAlpha = 1;
      ctx!.stroke();

      const projected: Array<{ i: number; p: Projected }> = [];
      for (let i = 0; i < cells.length; i++) {
        const c = cells[i]!;
        const p = project(c.x, c.y, c.z, rot);
        if (p) projected.push({ i, p });
      }
      projected.sort((a, b) => b.p.depth - a.p.depth);
      updateReveal(projected, click.idx);

      for (const { i, p } of projected) {
        const c = cells[i]!;
        if (c.rev < 0.01) continue;
        let glow = 0.5 + 0.35 * Math.sin(t * 1.6 + c.ph);
        if (wave.active) {
          const diff = Math.abs(Math.hypot(p.sx - wave.x, p.sy - wave.y) - waveR);
          if (diff < band) glow += (1 - diff / band) * 0.95;
        }
        if (glow > 1) glow = 1;
        const size = 2.4 * 0.00000125 * (minDim / 700) * (CAM_Z / p.depth);
        ctx!.globalAlpha = c.rev * glow;
        ctx!.drawImage(neonSprite, p.sx - size / 2, p.sy - size / 2, size, size);
      }

      for (const e of endpoints) {
        const p = project(e.x, e.y, e.z, rot);
        if (!p) continue;
        let g = 0.7 + 0.3 * Math.sin(t * 2 + e.ph);
        if (wave.active) {
          const diff = Math.abs(Math.hypot(p.sx - wave.x, p.sy - wave.y) - waveR);
          if (diff < band) g += (1 - diff / band) * 0.95;
        }
        if (g > 1) g = 1;
        const size = (16 + g * 14) * (minDim / 700) * (CAM_Z / p.depth);
        ctx!.globalAlpha = g;
        ctx!.drawImage(glowSprite, p.sx - size / 2, p.sy - size / 2, size, size);
      }
      ctx!.globalAlpha = 1;
      ctx!.globalCompositeOperation = 'source-over';

      drawLid(HH / 2, t);
      drawLid(-HH / 2, t);

      if (wave.active && waveR > 1.4 * minDim) wave.active = false;
      raf = requestAnimationFrame(frame);
    }

    const onPointerDown = (e: MouseEvent) => {
      sendWave(e.clientX, e.clientY);
      selectAt(e.clientX, e.clientY);
    };
    cv.addEventListener('mousedown', onPointerDown);
    const onTouchStart = (e: TouchEvent) => {
      if (e.touches.length) {
        e.preventDefault();
        sendWave(e.touches[0]!.clientX, e.touches[0]!.clientY);
        selectAt(e.touches[0]!.clientX, e.touches[0]!.clientY);
      }
    };
    cv.addEventListener('touchstart', onTouchStart, { passive: false });

    resize();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    ro?.observe(cv);
    globalThis.addEventListener('resize', resize);
    raf = requestAnimationFrame(frame);

    return () => {
      cancelAnimationFrame(raf);
      ro?.disconnect();
      globalThis.removeEventListener('resize', resize);
      cv.removeEventListener('mousedown', onPointerDown);
      cv.removeEventListener('touchstart', onTouchStart);
    };
  }, []);

  return <div className="brain-wrap" aria-label="Brain cells — neural cylinder">
    <canvas ref={canvasRef} />
    <div className="brain-label">brain cells · click to send a wave</div>
  </div>;
}

export default BrainCanvas;
