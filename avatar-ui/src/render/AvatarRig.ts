import * as T from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { PoseOut } from '../core/engine';

export type Quality = 'high' | 'medium' | 'low';
// Legacy decimated tiers — the only avatar model. (The opt-in ?xp XP-rig
// integration — alternate GLB, rest-frame retargeting, gait/spine transfers —
// was removed; the legacy tiers are the product.)
export const MODEL: Record<Quality, string> = { high: 'models/jinx-full.glb', medium: 'models/jinx-medium.glb', low: 'models/jinx-low.glb' };
const REQUIRED_BONES = ['root', 'pelvis', 'spine', 'chest', 'neck', 'head', 'upperarm_R', 'upperarm_L', 'forearm_R', 'forearm_L', 'wrist_R', 'wrist_L', 'thigh_R', 'thigh_L', 'shin_R', 'shin_L', 'ankle_R', 'ankle_L', 'eye_R', 'eye_L', 'braid_R_01', 'braid_L_01'];
const REQUIRED_MORPHS = ['jawOpen', 'eyeBlinkL', 'eyeBlinkR', 'mouthSmileL', 'mouthFunnel', 'mouthPucker', 'mouthRollLower', 'browInnerUp'];
// Legacy joint world rest quaternions are identity (game-export convention), so engine
// joint quaternions are world-aligned rotations of the bind pose and apply() sets
// them directly on the matching bones.
const STEP = 1 / 120, V = () => new T.Vector3(), Qn = () => new T.Quaternion();
const UP = new T.Vector3(0, 1, 0);

interface Chain { bones: T.Bone[]; rest: T.Vector3[]; len: number[]; dir: T.Vector3[]; p: T.Vector3[]; o: T.Vector3[] }
interface Ball { bone: T.Bone; off: T.Vector3; r: number; at: T.Vector3 }

/**
 * Smooths shading across the legacy GLB's non-indexed triangle soup. Duplicate
 * corners sit ~1-3 mm apart (decimation cracks) with inconsistent per-face
 * normals, which reads as hard facets on the cheeks/jaw. Vertices are greedily
 * clustered by centroid proximity; every cluster receives the area-weighted
 * average of its triangles' face normals (base normals, plus morph-target
 * normals when present). Positions, topology, morph shapes and skinning are
 * untouched — shading only.
 */
function smoothWeldedNormals(geo: T.BufferGeometry, tol = .003) {
  const pos = geo.attributes.position as T.BufferAttribute | undefined;
  if (!pos) return;
  const n = pos.count, v = new T.Vector3();
  const cluster = new Int32Array(n).fill(-1);
  const sums: T.Vector3[] = [], counts: number[] = [];
  const grid = new Map<string, number[]>();
  for (let i = 0; i < n; i++) {
    v.fromBufferAttribute(pos, i);
    const cx = Math.floor(v.x / tol), cy = Math.floor(v.y / tol), cz = Math.floor(v.z / tol);
    let best = -1, bestD = tol;
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
      for (const j of grid.get(`${cx + dx},${cy + dy},${cz + dz}`) ?? []) {
        const c = cluster[j]!;
        const d = sums[c]!.clone().multiplyScalar(1 / counts[c]!).distanceTo(v);
        if (d < bestD) { bestD = d; best = c; }
      }
    }
    if (best < 0) { best = sums.length; sums.push(new T.Vector3()); counts.push(0); }
    cluster[i] = best; sums[best]!.add(v); counts[best]!++;
    const key = `${cx},${cy},${cz}`; let arr = grid.get(key); if (!arr) { arr = []; grid.set(key, arr); } arr.push(i);
  }
  const smoothFor = (pAttr: T.BufferAttribute, nAttr: T.BufferAttribute) => {
    const acc = sums.map(() => new T.Vector3());
    const A = new T.Vector3(), B = new T.Vector3(), C = new T.Vector3(), ab = new T.Vector3(), ac = new T.Vector3(), fn = new T.Vector3();
    const idx = geo.index?.array, total = (idx ? idx.length : n) - ((idx ? idx.length : n) % 3);
    for (let t = 0; t < total; t += 3) {
      const ia = idx ? idx[t]! : t, ib = idx ? idx[t + 1]! : t + 1, ic = idx ? idx[t + 2]! : t + 2;
      A.fromBufferAttribute(pAttr, ia); B.fromBufferAttribute(pAttr, ib); C.fromBufferAttribute(pAttr, ic);
      fn.crossVectors(ab.subVectors(B, A), ac.subVectors(C, A)); // magnitude = 2*area (area weighting)
      acc[cluster[ia]!]!.add(fn); acc[cluster[ib]!]!.add(fn); acc[cluster[ic]!]!.add(fn);
    }
    for (let i = 0; i < n; i++) {
      const a = acc[cluster[i]!]!;
      if (a.lengthSq() > 1e-12) { a.normalize(); nAttr.setXYZ(i, a.x, a.y, a.z); }
    }
    nAttr.needsUpdate = true;
  };
  let nrm = geo.attributes.normal as T.BufferAttribute | undefined;
  if (!nrm) {
    const arr = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) arr[i * 3 + 2] = 1;
    nrm = new T.BufferAttribute(arr, 3); geo.setAttribute('normal', nrm);
  }
  smoothFor(pos, nrm);
  const mpos = geo.morphAttributes.position, mnrm = geo.morphAttributes.normal;
  if (mpos && mnrm) for (let i = 0; i < Math.min(mpos.length, mnrm.length); i++) smoothFor(mpos[i] as T.BufferAttribute, mnrm[i] as T.BufferAttribute);
}

function smoothstep(x: number, a: number, b: number) {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

/**
 * Localised smoothing for the ear<->eye band on both sides of the face
 * (temple + cheekbone) — the region flagged as flat/faceted in profile. A
 * feathered mask over bind-space positions (|x| 30-90 mm lateral, y
 * 1.40-1.545 m, z -50..56 mm) confines the effect to that band: two masked
 * Laplacian position passes (base + morph targets, cumulative displacement
 * clamped to 0.8 mm), a weld-normal refresh, then three masked
 * neighbour-blur passes on the normals. Measured on the GLB: adjacent-normal
 * angle in the band drops 8.4° -> 6.0° mean (p90 25° -> 14.5°). Vertices
 * outside the mask are untouched.
 */
function smoothEarEyeRegion(geo: T.BufferGeometry) {
  const posAttr = geo.attributes.position as T.BufferAttribute | undefined;
  if (!posAttr || !geo.index) return;
  const n = posAttr.count;
  const idx = geo.index.array, total = idx.length - (idx.length % 3);
  const nbrs: number[][] = Array.from({ length: n }, () => []);
  const seen = new Set<number>();
  const add = (a: number, b: number) => {
    if (a === b) return;
    const k = a < b ? a * n + b : b * n + a;
    if (seen.has(k)) return;
    seen.add(k); nbrs[a]!.push(b); nbrs[b]!.push(a);
  };
  for (let t = 0; t < total; t += 3) { const a = idx[t]!, b = idx[t + 1]!, c = idx[t + 2]!; add(a, b); add(b, c); add(c, a); }
  const v = new T.Vector3();
  const wts = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    v.fromBufferAttribute(posAttr, i);
    const x = Math.abs(v.x);
    const wx = smoothstep(x, .030, .048) * (1 - smoothstep(x, .072, .090));
    const wy = smoothstep(v.y, 1.400, 1.425) * (1 - smoothstep(v.y, 1.515, 1.545));
    const wz = smoothstep(v.z, -.050, -.032) * (1 - smoothstep(v.z, .038, .056));
    wts[i] = wx * wy * wz;
  }
  if (!wts.some(w => w > 0)) return;
  const posPass = (attr: T.BufferAttribute) => {
    const src0 = (attr.array as Float32Array).slice();
    for (let pass = 0; pass < 2; pass++) {
      const src = (attr.array as Float32Array).slice(), dst = src.slice();
      for (let i = 0; i < n; i++) {
        const w = wts[i]!, nb = nbrs[i]!;
        if (w <= 0 || !nb.length) continue;
        let ax = 0, ay = 0, az = 0;
        for (const j of nb) { ax += src[j * 3]!; ay += src[j * 3 + 1]!; az += src[j * 3 + 2]!; }
        const m = nb.length, s = .5 * w;
        let px = src[i * 3]! + s * (ax / m - src[i * 3]!);
        let py = src[i * 3 + 1]! + s * (ay / m - src[i * 3 + 1]!);
        let pz = src[i * 3 + 2]! + s * (az / m - src[i * 3 + 2]!);
        const dx = px - src0[i * 3]!, dy = py - src0[i * 3 + 1]!, dz = pz - src0[i * 3 + 2]!;
        const dl = Math.hypot(dx, dy, dz);
        if (dl > .0008) { const k = .0008 / dl; px = src0[i * 3]! + dx * k; py = src0[i * 3 + 1]! + dy * k; pz = src0[i * 3 + 2]! + dz * k; }
        dst[i * 3] = px; dst[i * 3 + 1] = py; dst[i * 3 + 2] = pz;
      }
      attr.array.set(dst);
    }
    attr.needsUpdate = true;
  };
  for (const a of [posAttr, ...((geo.morphAttributes.position ?? []) as T.BufferAttribute[])]) posPass(a);
  smoothWeldedNormals(geo); // refresh normals from the relaxed positions
  const blur = (nAttr: T.BufferAttribute) => {
    for (let it = 0; it < 3; it++) {
      const src = (nAttr.array as Float32Array).slice(), dst = src.slice();
      for (let i = 0; i < n; i++) {
        const w = wts[i]!, nb = nbrs[i]!;
        if (w <= 0 || !nb.length) continue;
        let ax = 0, ay = 0, az = 0;
        for (const j of nb) { ax += src[j * 3]!; ay += src[j * 3 + 1]!; az += src[j * 3 + 2]!; }
        const m = nb.length, s = w * .9;
        const x = src[i * 3]! * (1 - s) + (ax / m) * s, y = src[i * 3 + 1]! * (1 - s) + (ay / m) * s, z = src[i * 3 + 2]! * (1 - s) + (az / m) * s;
        const l = Math.hypot(x, y, z) || 1;
        dst[i * 3] = x / l; dst[i * 3 + 1] = y / l; dst[i * 3 + 2] = z / l;
      }
      nAttr.array.set(dst);
    }
    nAttr.needsUpdate = true;
  };
  const nrm = geo.attributes.normal as T.BufferAttribute | undefined;
  if (nrm) blur(nrm);
  const mnrm = geo.morphAttributes.normal;
  if (mnrm) for (const a of mnrm) blur(a as T.BufferAttribute);
}

export class AvatarRig {
  readonly group = new T.Group();
  readonly bones = new Map<string, T.Bone>();
  private morphed: T.Mesh[] = []; private chains: Chain[] = []; private balls: Ball[] = []; private acc = 0; private pelvisRest = V();
  private fringe: T.Bone[] = []; private lastHead = Qn(); private fr = { x: 0, z: 0, vx: 0, vz: 0 };
  private t1 = V(); private t2 = V(); private q1 = Qn(); private q2 = Qn(); private q3 = Qn(); private hit = V();
  private headOff = new T.Vector3(0, .08, .05);
  private pdir = V();
  /** Height of the furniture under a point, or -1 when there is none. Set by the scene; braids rest on it. */
  surface: ((x: number, z: number) => number) | null = null; frontEdge = -.16;
  /** Turntable yaw (radians) premultiplied over the engine root rotation; driven by the cursor in Stage3D. */
  turn = 0;
  private constructor(readonly scene: T.Object3D) {
    this.group.add(scene);
    scene.traverse(o => {
      if ((o as T.Bone).isBone) this.bones.set(o.name, o as T.Bone);
      const m = o as T.Mesh; if (m.isMesh) { m.frustumCulled = false; m.castShadow = true; m.receiveShadow = !/face|eyeball|hair|teeth|cavity/.test(m.name); if (m.morphTargetDictionary) this.morphed.push(m); }
    });
    // 'face' lookup: GLTFLoader names primitive children from the glTF mesh name and
    // reserves the node name first, so a multi-primitive face mesh arrives as
    // face_1/face_2 (single-primitive legacy models arrive as exactly 'face').
    const face = this.morphed.find(m => m.name === 'face')
      ?? this.morphed.find(m => /^face(_\d+)?$/.test(m.name))
      ?? this.morphed.find(m => REQUIRED_MORPHS.every(n => m.morphTargetDictionary?.[n] !== undefined));
    const missing = REQUIRED_BONES.filter(b => !this.bones.has(b)), mm = REQUIRED_MORPHS.filter(n => face?.morphTargetDictionary?.[n] === undefined);
    if (missing.length || mm.length) throw new Error(`Character file is incomplete: ${[...missing, ...mm].join(', ')}`);
    // De-crack the face soup's per-face normals (cheek/jaw facets) — shading only.
    for (const m of this.morphed) smoothWeldedNormals(m.geometry);
    // Targeted temple/cheekbone smoothing between ear and eye (both sides).
    if (face) smoothEarEyeRegion(face.geometry);
    this.pelvisRest.copy(this.bones.get('pelvis')!.position); this.group.updateMatrixWorld(true);
    for (const s of ['R', 'L']) {
      // Discover the chain (sorted by numeric suffix) instead of assuming 12 segments.
      const bones = [...this.bones.values()]
        .filter(b => new RegExp(`^braid_${s}_\\d+$`).test(b.name))
        .sort((a, b) => parseInt(a.name.slice(-2), 10) - parseInt(b.name.slice(-2), 10));
      const rest = bones.map(b => b.getWorldPosition(V())), last = rest.length - 1;
      const end = rest[last]!.clone().multiplyScalar(2).sub(rest[last - 1]!); rest.push(end); const dir = bones.map((_, i) => rest[i + 1]!.clone().sub(rest[i]!));
      this.chains.push({ bones, rest, len: dir.map(d => d.length()), dir: dir.map(d => d.normalize()), p: rest.map(r => r.clone()), o: rest.map(r => r.clone()) });
    }
    // Ball offsets are authored in legacy bone-local space.
    const ball = (b: string, x: number, y: number, z: number, r: number) => {
      this.balls.push({ bone: this.bones.get(b)!, off: new T.Vector3(x, y, z), r, at: V() });
    };
    ball('chest', 0, .06, .01, .115); ball('chest', .07, .12, 0, .085); ball('chest', -.07, .12, 0, .085); ball('spine', 0, .03, .02, .105); ball('pelvis', .06, -.02, 0, .115); ball('pelvis', -.06, -.02, 0, .115); ball('pelvis', 0, -.02, .1, .1); ball('neck', 0, .02, 0, .062); // front-centre pelvis ball: swinging braids/cloth drape over the thighs when seated, not down the lap centre
    ball('chest', 0, .15, -.04, .105); ball('spine', 0, .08, -.05, .1); ball('neck', 0, .02, -.04, .07); // back balls: the torso back sits ~0.09-0.10 m behind the spine axis (measured from jinx-full.glb); without these, braid tips sink into the shoulder blades/lower back
    for (const s of ['R', 'L']) { const k = s === 'R' ? -1 : 1; ball(`upperarm_${s}`, k * .02, -.08, 0, .05); ball(`forearm_${s}`, 0, -.02, 0, .045); ball(`thigh_${s}`, k * .01, -.14, 0, .085); ball(`thigh_${s}`, k * .02, -.32, 0, .07); }
    this.fringe = ['fringe_1', 'fringe_2', 'fringe_3'].map(n => this.bones.get(n)!).filter(Boolean);
  }
  static async load(url: string, onProgress?: (f: number) => void): Promise<AvatarRig> {
    const g = await new GLTFLoader().loadAsync(url, e => { if (e.total) onProgress?.(e.loaded / e.total); });
    return new AvatarRig(g.scene);
  }
  apply(p: PoseOut) {
    this.group.position.fromArray(p.rootPos); this.group.quaternion.fromArray(p.rootQ);
    if (this.turn) { this.q1.setFromAxisAngle(UP, this.turn); this.group.quaternion.premultiply(this.q1); }
    const pelvisBone = this.bones.get('pelvis')!;
    pelvisBone.position.copy(this.pelvisRest).add(this.t1.fromArray(p.pelvis));
    // Engine joint quaternions are authored in legacy bone-local frames (world-aligned
    // bind pose), so they are set directly on the matching bones. Bones the engine does
    // not drive keep their GLB rest local rotation.
    p.joints.forEach((q, n) => { this.bones.get(n)?.quaternion.fromArray(q); });
    for (const m of this.morphed) { const d = m.morphTargetDictionary!, w = m.morphTargetInfluences!; for (const n in d) w[d[n]!] = p.morphs[n] ?? 0; }
  }
  /** Braids: position-based chain at a fixed step, so motion is the same at any frame rate. */
  physics(dt: number, enabled = true) {
    this.group.updateMatrixWorld(true); const head = this.bones.get('head')!, hq = head.getWorldQuaternion(this.q1).clone();
    for (const b of this.balls) b.bone.localToWorld(b.at.copy(b.off));
    this.acc = Math.min(this.acc + dt, .1); let n = 0; while (this.acc >= STEP) { this.acc -= STEP; n++; }
    for (const c of this.chains) {
      const anchor = c.bones[0]!.getWorldPosition(V());
      if (c.p[0]!.distanceTo(anchor) > .6) this.resetChain(c, anchor, hq);
      const a0 = c.p[0]!.clone();
      for (let k = 1; k <= n; k++) {
        c.p[0]!.lerpVectors(a0, anchor, k / n);
        for (let i = 1; i < c.p.length; i++) {
          const p = c.p[i]!, o = c.o[i]!; this.t1.copy(p).sub(o).multiplyScalar(.978); o.copy(p); p.add(this.t1); p.y -= 9.8 * STEP * STEP;
          if (i < 4) { this.t2.copy(c.dir[i - 1]!).applyQuaternion(hq).multiplyScalar(c.len[i - 1]!).add(c.p[i - 1]!); p.lerp(this.t2, [.10, .03, .01][i - 1]!); }
        }
        for (let it = 0; it < 4; it++) {
          for (let i = 1; i < c.p.length; i++) { const a = c.p[i - 1]!, p = c.p[i]!; this.t1.copy(p).sub(a); const l = this.t1.length() || 1e-6; this.t1.multiplyScalar((l - c.len[i - 1]!) / l); if (i === 1) p.sub(this.t1); else { p.addScaledVector(this.t1, -.6); a.addScaledVector(this.t1, .4); } }
          for (let i = 2; i < c.p.length; i++) { const p = c.p[i]!; for (const b of this.balls) { this.t1.copy(p).sub(b.at); const l = this.t1.length(), r = b.r + .03; if (l < r && l > 1e-5) this.push(p, c.o[i]!, this.hit.copy(this.t1).multiplyScalar((r - l) / l)); }
            if (p.y < .03) this.push(p, c.o[i]!, this.hit.set(0, .03 - p.y, 0));
            if (this.surface && p.z < this.frontEdge + .02) { const top = this.surface(p.x, p.z) + .024, up = top - p.y, fwd = this.frontEdge + .02 - p.z; if (up > 0 && top > .03) this.push(p, c.o[i]!, up < .14 || fwd > .1 ? this.hit.set(0, up, 0) : this.hit.set(0, 0, fwd)); } }
        }
      }
      if (!enabled) this.resetChain(c, anchor, hq);
      const parentQ = this.q3.copy(hq);
      // Parallel transport along the chain: segment 0 anchors to the head frame,
      // later segments rotate by the direction change only — no independent per-segment twist.
      let prevDir: T.Vector3 | null = null;
      c.bones.forEach((b, i) => {
        this.t1.copy(c.p[i + 1]!).sub(c.p[i]!).normalize();
        const w = prevDir ? this.q2.setFromUnitVectors(prevDir, this.t1).multiply(parentQ)
          : this.q2.setFromUnitVectors(this.t2.copy(c.dir[i]!).applyQuaternion(hq), this.t1).multiply(hq);
        b.quaternion.copy(parentQ).invert().multiply(w); parentQ.copy(w); prevDir = (prevDir ?? this.pdir).copy(this.t1);
      });
    }
    if (this.fringe.length && dt > 0) {
      const d = this.lastHead.clone().invert().multiply(hq), s = this.fr, k = Math.min(dt, .033); this.lastHead.copy(hq); const ax = d.x * 2 / k, az = d.z * 2 / k + d.y * 1.2 / k;
      s.vx += (-s.x * 90 - s.vx * 9 - ax * 2.2) * k; s.vz += (-s.z * 90 - s.vz * 9 - az * 2.2) * k; s.x = T.MathUtils.clamp(s.x + s.vx * k, -.16, .16); s.z = T.MathUtils.clamp(s.z + s.vz * k, -.2, .2);
      this.fringe.forEach((b, i) => b.rotation.set(Math.max(-.06, s.x) * (.3 + i * .35), 0, s.z * (.3 + i * .35)));
    }
  }
  /** Moves a braid point out of a solid without turning the correction into speed, and lets it drag on contact. */
  private push(p: T.Vector3, o: T.Vector3, d: T.Vector3) { p.add(d); o.add(d).lerp(p, .06); }
  private resetChain(c: Chain, anchor: T.Vector3, _hq: T.Quaternion) { c.p[0]!.copy(anchor); for (let i = 1; i < c.p.length; i++) { c.p[i]!.copy(c.p[i - 1]!).addScaledVector(this.t1.set(0, -1, -.12).normalize(), c.len[i - 1]!); } c.p.forEach((p, i) => c.o[i]!.copy(p)); }
  headWorld(out: T.Vector3) { return this.bones.get('head')!.localToWorld(out.copy(this.headOff)); }
  stats() { let tris = 0; this.scene.traverse(o => { const m = o as T.Mesh; if (m.isMesh) tris += (m.geometry.index?.count ?? 0) / 3; }); return { triangles: tris, bones: this.bones.size }; }
  dispose() {
    this.scene.traverse(o => { const m = o as T.Mesh; if (!m.isMesh) return; m.geometry.dispose(); (m as T.SkinnedMesh).skeleton?.dispose(); for (const x of ([] as T.Material[]).concat(m.material)) { for (const v of Object.values(x)) if (v instanceof T.Texture) v.dispose(); x.dispose(); } });
    this.group.removeFromParent();
  }
}
