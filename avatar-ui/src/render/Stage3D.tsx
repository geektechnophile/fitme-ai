import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import * as T from 'three';
import type { AvatarController } from '../core/controller';
import { damp } from '../core/math';
import { AvatarRig, MODEL, type Quality } from './AvatarRig';
import { BACKDROP, cameraFor, loungeTop, Workshop, type Shot } from './Workshop';

export interface StageStats { fps: number; low: number; quality: Quality; triangles: number; drawCalls: number; loadMs: number }
interface Props { ctl: AvatarController; hidden: boolean; onProgress(f: number): void; onReady(): void; onError(m: string): void; onLost(): void; onStats?(s: StageStats): void }
const DOWN: Record<Quality, Quality> = { high: 'medium', medium: 'low', low: 'low' };
export const firstQuality = (): Quality => ((navigator.hardwareConcurrency || 4) <= 4 || matchMedia('(pointer: coarse)').matches ? 'medium' : 'high');

interface TurnState { cur: number; target: number; drag: boolean; lastAngle: number | null }
function Scene({ ctl, quality, dropQuality, turn, onProgress, onReady, onError, onStats }: Omit<Props, 'hidden' | 'onLost'> & { quality: Quality; dropQuality(): void; turn: { current: TurnState } }) {
  const { scene, camera, size, gl } = useThree(), rig = useRef<AvatarRig | null>(null), shop = useRef<Workshop | null>(null), look = useRef<{ x: number; y: number; z: number; look: number } | null>(null);
  const perf = useRef({ frames: [] as number[], slow: 0, grace: 4, report: 0, loadMs: 0 });
  useEffect(() => { const w = new Workshop(quality); shop.current = w; scene.add(w.group); return () => { w.dispose(); shop.current = null; }; }, [scene, quality]);
  useEffect(() => {
    let off = false; const t0 = performance.now();
    const install = (r: AvatarRig) => { if (off) { r.dispose(); return; } rig.current?.dispose(); rig.current = r; scene.add(r.group); perf.current.loadMs = performance.now() - t0; perf.current.grace = 3; onReady(); };
    const fail = (e: unknown) => { if (!off) onError(e instanceof Error ? e.message : 'The character could not be loaded.'); };
    const url = MODEL[quality];
    console.info(`[edna] loading avatar model ${url}`);
    AvatarRig.load(url, f => { if (!off) onProgress(f); }).then(install).catch(fail);
    return () => { off = true; };
  }, [quality, scene]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { rig.current?.dispose(); rig.current = null; }, []);
  useFrame((_, dtRaw) => {
    const dt = Math.min(dtRaw, .25), s = ctl.getView().settings, cam = camera as T.PerspectiveCamera; const pose = ctl.update(dt, cam.position.toArray() as [number, number, number]);
    const tn = turn.current;
    if (tn.drag) tn.cur = tn.target; else { const d = ((tn.target - tn.cur + Math.PI * 3) % (Math.PI * 2)) - Math.PI; tn.cur += d * Math.min(1, dt * 8); }
    const r = rig.current; if (r) { r.turn = tn.cur; r.apply(pose); r.surface = pose.lounge > .9 ? (x, z) => loungeTop(x, z, pose.dent) : null; r.physics(dt, s.motion !== 'reduced' || true); } shop.current?.update(pose, dt);
    const p = ctl.engine.posture, small = size.height < 250, shot: Shot = p === 'sleeping' || (ctl.engine.target === 'sleeping' && p === 'sitting') ? 'lying' : s.framing !== 'auto' ? s.framing : small ? 'face' : p === 'standing' && ctl.engine.target === 'standing' ? 'half' : 'full';
    const c = cameraFor(shot, size.width / size.height), l = look.current; if (!l || !s.cameraMoves) look.current = c; else { l.x = damp(l.x, c.x, .5, dt); l.y = damp(l.y, c.y, .5, dt); l.z = damp(l.z, c.z, .5, dt); l.look = damp(l.look, c.look, .5, dt); }
    const v = look.current!; cam.position.set(v.x, v.y, v.z); cam.lookAt(v.x, v.look, 0);
    const q = perf.current; q.frames.push(dtRaw); if (q.frames.length > 300) q.frames.shift(); q.grace -= dt; q.report += dt; const recent = q.frames.slice(-30), fps = recent.length / recent.reduce((a, b) => a + b, 0);
    q.slow = q.grace < 0 && fps < 30 && s.quality === 'auto' ? q.slow + dt : 0; if (q.slow > 5) { q.slow = 0; q.grace = 8; dropQuality(); }
    if (onStats && q.report > .5) { q.report = 0; const sorted = [...q.frames].sort((a, b) => b - a), n = Math.max(1, Math.floor(sorted.length / 100)); onStats({ fps, low: n / sorted.slice(0, n).reduce((a, b) => a + b, 0), quality, triangles: r?.stats().triangles ?? 0, drawCalls: gl.info.render.calls, loadMs: q.loadMs }); }
  });
  return null;
}
export default function Stage3D(p: Props) {
  const choice = useQuality(p.ctl), [auto, setAuto] = useState<Quality>(firstQuality), quality = choice === 'auto' ? auto : choice;
  const turn = useRef<TurnState>({ cur: 0, target: 0, drag: false, lastAngle: null });
  const dpr = useMemo(() => Math.min(devicePixelRatio || 1, quality === 'high' ? 2 : quality === 'medium' ? 1.5 : 1), [quality]);
  return <Canvas flat dpr={dpr} shadows={quality === 'low' ? false : 'percentage'} frameloop={p.hidden ? 'never' : 'always'} camera={{ fov: 24, near: .05, far: 30, position: [0, 1.25, 3] }} gl={{ antialias: true, powerPreference: 'high-performance' }} aria-hidden
    onCreated={({ gl, scene }) => { scene.background = new T.Color(BACKDROP); const el = gl.domElement; el.style.touchAction = 'none'; el.style.cursor = 'grab';
      // Cursor turntable: while the pointer button is held (drag), the avatar follows
      // the pointer's angle around the stage centre, so orbiting the cursor in a full
      // circle rotates the avatar 360° (either direction). Plain hover never rotates.
      // Screen-space angle increases clockwise; three.js yaw positive is
      // counter-clockwise from above, hence the sign flip. Deadzone near centre (angle
      // is unstable there) re-anchors instead of accumulating noise.
      const angleOf = (e: PointerEvent): number | null => {
        const r = el.getBoundingClientRect(), dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2);
        return Math.hypot(dx, dy) < 48 ? null : Math.atan2(dy, dx);
      };
      el.addEventListener('pointerdown', e => { const t = turn.current; t.drag = true; t.lastAngle = angleOf(e); el.style.cursor = 'grabbing'; try { el.setPointerCapture(e.pointerId); } catch { /* already released */ } });
      el.addEventListener('pointermove', e => {
        const t = turn.current;
        if (!t.drag) return; // rotate only while the mouse button is held down
        const a = angleOf(e);
        if (a === null) { t.lastAngle = null; return; }
        if (t.lastAngle !== null) { const d = ((a - t.lastAngle + Math.PI * 3) % (Math.PI * 2)) - Math.PI; t.target -= d; }
        t.lastAngle = a;
      });
      const endDrag = () => { turn.current.drag = false; turn.current.lastAngle = null; el.style.cursor = 'grab'; };
      el.addEventListener('pointerup', endDrag); el.addEventListener('pointercancel', endDrag);
      el.addEventListener('webglcontextlost', e => { e.preventDefault(); p.onLost(); }); }}>
    <Scene {...p} quality={quality} turn={turn} dropQuality={() => setAuto(q => DOWN[q])} />
  </Canvas>;
}
function useQuality(ctl: AvatarController) { const [q, set] = useState(ctl.getView().settings.quality); useEffect(() => ctl.subscribe(() => set(ctl.getView().settings.quality)), [ctl]); return q; }
