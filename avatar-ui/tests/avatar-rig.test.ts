import * as T from 'three';
import { describe, expect, it } from 'vitest';
import { AvatarRig } from '../src/render/AvatarRig';
import type { PoseOut } from '../src/core/engine';
import type { Q } from '../src/core/math';
import type { Morphs } from '../src/core/lipsync';
import { AvatarEngine } from '../src/core/engine';
import { EMOTION } from '../src/core/presets';

// Synthetic skeleton with legacy-style world-aligned identity rest frames (like
// jinx-*.glb): engine quaternions are legacy bone-local rotations, so apply()
// sets them directly on the matching bones.
const bone = (name: string, parent: T.Object3D, x = 0, y = 0, z = 0) => {
  const b = new T.Bone(); b.name = name; b.position.set(x, y, z); parent.add(b); return b;
};
const qx = (deg: number) => new T.Quaternion().setFromAxisAngle(new T.Vector3(1, 0, 0), deg * Math.PI / 180);
function fakeScene() {
  const scene = new T.Group();
  const root = bone('root', scene);
  const pelvis = bone('pelvis', root, 0, .9, 0);
  const spine = bone('spine', pelvis, 0, .1, 0);
  const chest = bone('chest', spine, 0, .13, 0);
  const neck = bone('neck', chest, 0, .19, 0);
  const head = bone('head', neck, 0, .07, 0);
  bone('eye_L', head, .03, .1, .05); bone('eye_R', head, -.03, .1, .05);
  const uaL = bone('upperarm_L', chest, .13, .15, 0);
  const faL = bone('forearm_L', uaL, .25, 0, 0);
  bone('wrist_L', faL, .22, 0, 0);
  const uaR = bone('upperarm_R', chest, -.13, .15, 0);
  const faR = bone('forearm_R', uaR, -.25, 0, 0);
  bone('wrist_R', faR, -.22, 0, 0);
  for (const sd of ['L', 'R']) {
    const th = bone(`thigh_${sd}`, pelvis, (sd === 'L' ? 1 : -1) * .07, -.03, 0);
    const sh = bone(`shin_${sd}`, th, 0, -.41, 0);
    bone(`ankle_${sd}`, sh, 0, -.32, 0);
    bone(`braid_${sd}_01`, head, 0, .05, 0); bone(`braid_${sd}_02`, head, 0, .05, 0);
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.Float32BufferAttribute([0, 0, 0], 3));
  geo.morphAttributes.position = ['jawOpen', 'eyeBlinkL', 'eyeBlinkR', 'mouthSmileL', 'mouthFunnel', 'mouthPucker', 'mouthRollLower', 'browInnerUp']
    .map(n => { const a = new T.Float32BufferAttribute([0, 0, 0], 3); a.name = n; return a; });
  const face = new T.Mesh(geo); face.name = 'face'; head.add(face);
  return { scene, head, uaL, faL, face };
}
const makeRig = (scene: T.Object3D) => new (AvatarRig as unknown as new (s: T.Object3D) => AvatarRig)(scene);
const pose = (joints: Record<string, T.Quaternion> = {}, pelvis: [number, number, number] = [0, 0, 0], morphs: Morphs = {}): PoseOut => ({
  rootPos: [0, 0, 0], rootQ: [0, 0, 0, 1], pelvis,
  joints: new Map<string, Q>(Object.entries(joints).map(([k, q]): [string, Q] => [k, [q.x, q.y, q.z, q.w]])),
  morphs, dent: 0, lounge: 0, crate: 0, floorSpeed: 0, heading: 0, speechMouth: 0,
});
const worldQ = (o: T.Object3D) => o.getWorldQuaternion(new T.Quaternion());

describe('AvatarRig direct legacy-frame apply', () => {
  it('sets engine joint quaternions directly on matching bones', () => {
    const f = fakeScene(), rig = makeRig(f.scene);
    const engineQ = qx(-90);
    rig.apply(pose({ upperarm_L: engineQ }));
    rig.group.updateMatrixWorld(true);
    expect(worldQ(f.uaL).angleTo(engineQ)).toBeLessThan(1e-3);
    expect(worldQ(f.faL).angleTo(engineQ)).toBeLessThan(1e-3); // undriven child follows its parent
  });
  it('leaves undriven branches at rest', () => {
    const f = fakeScene(), rig = makeRig(f.scene);
    rig.group.updateMatrixWorld(true);
    const restHead = worldQ(f.head).clone();
    rig.apply(pose({ upperarm_L: qx(-90) }));
    rig.group.updateMatrixWorld(true);
    expect(worldQ(f.head).angleTo(restHead)).toBeLessThan(1e-4);
  });
  it('pelvis engine offset moves the pelvis bone directly', () => {
    const rig = makeRig(fakeScene().scene);
    rig.apply(pose({}, [0, -.05, 0]));
    rig.group.updateMatrixWorld(true);
    const y = rig.bones.get('pelvis')!.getWorldPosition(new T.Vector3()).y;
    expect(Math.abs(y - .85)).toBeLessThan(.01); // fixture pelvis rest Y .9 + engine offset -.05
  });
  it('writes PoseOut morph weights onto the face mesh', () => {
    const f = fakeScene(), rig = makeRig(f.scene);
    rig.apply(pose({}, [0, 0, 0], { jawOpen: .5 }));
    const idx = f.face.morphTargetDictionary!.jawOpen!;
    expect(f.face.morphTargetInfluences![idx]).toBeCloseTo(.5);
  });
});

describe('engine preset morphs (legacy canonical set)', () => {
  const run = (e: AvatarEngine) => { let p!: PoseOut; for (let i = 0; i < 120; i++) p = e.update(1 / 60, { camera: [0, 1.25, 3], speech: null, userLevel: null }); return p; };
  it('presets carry canonical legacy morphs', () => {
    expect(EMOTION.happy.face.mouthSmileL).toBeGreaterThan(0);
    expect(EMOTION.sad.face.browInnerUp).toBeGreaterThan(0);
    expect(EMOTION.angry.face.browDownL).toBeGreaterThan(0);
    expect(EMOTION.laughing.face.jawOpen).toBeGreaterThan(0);
  });
  it('engine emotion drives mouthSmileL into PoseOut morphs', () => {
    const e = new AvatarEngine(3); e.setEmotion('happy', 1);
    expect(run(e).morphs.mouthSmileL ?? 0).toBeGreaterThan(.4);
  });
  it('overrides.morphs lands in PoseOut', () => {
    const e = new AvatarEngine(3); e.overrides.morphs = { jawOpen: .9 };
    expect(run(e).morphs.jawOpen ?? 0).toBeCloseTo(.9);
  });
});

describe('face soup normal smoothing', () => {
  it('averages normals across cracked shared corners without moving vertices', () => {
    const f = fakeScene();
    const geo = new T.BufferGeometry();
    // Two triangles sharing an edge; duplicate corners offset ~1-1.4 mm (decimation
    // cracks), second triangle bent away, input normals deliberately inconsistent.
    const P = [0, 0, 0, .02, 0, 0, .02, .02, 0, .021, 0, .001, .04, .02, -.01, .02, .02, .001];
    geo.setAttribute('position', new T.Float32BufferAttribute(P, 3));
    geo.setAttribute('normal', new T.Float32BufferAttribute([0, 0, 1, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0, 0, 1, 0, 0], 3));
    geo.morphAttributes.position = ['jawOpen', 'eyeBlinkL', 'eyeBlinkR', 'mouthSmileL', 'mouthFunnel', 'mouthPucker', 'mouthRollLower', 'browInnerUp']
      .map(n => { const a = new T.Float32BufferAttribute(new Float32Array(18), 3); a.name = n; return a; });
    f.face.geometry.dispose(); f.face.geometry = geo;
    makeRig(f.scene);
    const nrm = geo.attributes.normal as T.BufferAttribute;
    const at = (i: number) => new T.Vector3().fromBufferAttribute(nrm, i);
    // shared-corner families (verts 1/3 and 2/5) now shade identically
    expect(at(1).angleTo(at(3))).toBeLessThan(1e-3);
    expect(at(2).angleTo(at(5))).toBeLessThan(1e-3);
    // and the shared normal lies between the two triangles' face normals
    const tri1n = new T.Vector3(0, 0, 1);
    const tri2n = new T.Vector3().crossVectors(
      new T.Vector3(.04, .02, -.01).sub(new T.Vector3(.021, 0, .001)),
      new T.Vector3(.02, .02, .001).sub(new T.Vector3(.021, 0, .001))).normalize();
    const between = at(1).angleTo(tri1n);
    expect(between).toBeGreaterThan(.05);
    expect(between).toBeLessThan(tri1n.angleTo(tri2n));
    expect(at(1).angleTo(tri2n)).toBeLessThan(tri1n.angleTo(tri2n));
    // positions untouched (shading-only change; float32 storage rounds the literals)
    const stored = (geo.attributes.position as T.BufferAttribute).array as Float32Array;
    for (let i = 0; i < P.length; i++) expect(stored[i]).toBeCloseTo(P[i]!, 6);
  });
});

describe('ear-eye region smoothing', () => {
  it('smooths only the masked temple band (both sides), displacement-clamped, control strip untouched', () => {
    const f = fakeScene();
    const geo = new T.BufferGeometry();
    const P: number[] = [], N: number[] = [], idx: number[] = [];
    const strip = (y0: number, y1: number, base: number) => {
      const start = P.length / 3;
      for (let i = 0; i < 20; i++) { const x = -.095 + i * .01; P.push(x, y0, base + (i % 2 ? .004 : -.004)); N.push(0, 0, 1); }
      for (let i = 0; i < 20; i++) { const x = -.095 + i * .01; P.push(x, y1, base); N.push(0, 0, 1); }
      for (let i = 0; i < 19; i++) {
        const a = start + i, b = start + i + 1, c = start + 20 + i, d = start + 21 + i;
        idx.push(a, b, c, b, d, c);
      }
      return start;
    };
    const masked = strip(1.465, 1.495, .02);   // inside ear<->eye mask band
    const control = strip(1.20, 1.23, .02);    // same ridge shape, outside mask (y too low)
    geo.setAttribute('position', new T.Float32BufferAttribute(P, 3));
    geo.setAttribute('normal', new T.Float32BufferAttribute(N, 3));
    geo.setIndex(idx);
    geo.morphAttributes.position = ['jawOpen', 'eyeBlinkL', 'eyeBlinkR', 'mouthSmileL', 'mouthFunnel', 'mouthPucker', 'mouthRollLower', 'browInnerUp']
      .map(nm => { const a = new T.Float32BufferAttribute(new Float32Array((P.length / 3) * 3), 3); a.name = nm; return a; });
    const before = (geo.attributes.position.array as Float32Array).slice();
    f.face.geometry.dispose(); f.face.geometry = geo;
    makeRig(f.scene);
    const pos = geo.attributes.position as T.BufferAttribute;
    expect(pos.count).toBe(P.length / 3); // no topology change
    const at = (i: number) => new T.Vector3().fromBufferAttribute(pos, i);
    // control strip: positions bit-identical
    for (let i = control; i < control + 40; i++) expect(at(i).distanceTo(new T.Vector3(before[i * 3]!, before[i * 3 + 1]!, before[i * 3 + 2]!))).toBeLessThan(1e-9);
    // masked strip centre (x~0.005, outside lateral band): unchanged
    expect(at(masked + 10).x).toBeCloseTo(before[(masked + 10) * 3]!, 6);
    expect(at(masked + 10).z).toBeCloseTo(before[(masked + 10) * 3 + 2]!, 6);
    // masked verts: moved but clamped to 0.8mm
    let maxDisp = 0;
    for (let i = masked; i < masked + 40; i++) maxDisp = Math.max(maxDisp, at(i).distanceTo(new T.Vector3(before[i * 3]!, before[i * 3 + 1]!, before[i * 3 + 2]!)));
    expect(maxDisp).toBeGreaterThan(1e-4);
    expect(maxDisp).toBeLessThanOrEqual(.00081);
    // masked ridge shades smoother than the identical control ridge
    const nrm = geo.attributes.normal as T.BufferAttribute;
    const atN = (i: number) => new T.Vector3().fromBufferAttribute(nrm, i);
    const meanAngle = (rowStart: number) => {
      let s = 0, c = 0;
      for (let i = 0; i < 19; i++) {
        const x0 = Math.abs(P[(rowStart + i) * 3]!), x1 = Math.abs(P[(rowStart + i + 1) * 3]!);
        if (x0 >= .04 && x1 <= .07) { s += atN(rowStart + i).angleTo(atN(rowStart + i + 1)); c++; }
      }
      return s / c;
    };
    expect(meanAngle(masked)).toBeLessThan(meanAngle(control) * .7);
  });
});

describe('cursor turntable yaw', () => {
  it('apply() premultiplies the turntable yaw over the engine root rotation', () => {
    const rig = makeRig(fakeScene().scene);
    rig.turn = Math.PI / 2;
    rig.apply(pose());
    const expected = new T.Quaternion().setFromAxisAngle(new T.Vector3(0, 1, 0), Math.PI / 2);
    expect(rig.group.quaternion.angleTo(expected)).toBeLessThan(1e-4);
  });
});
