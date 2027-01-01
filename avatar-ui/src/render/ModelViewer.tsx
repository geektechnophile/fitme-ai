import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

/** Minimal GLB viewer for the Outputs tab (View body / Compare 3D models):
 * loads any .glb, frames it, drag to spin, wheel to zoom. Plain three.js —
 * imported lazily by the caller so three stays out of the Workspace and
 * StudioView chunks (check-chunks). */
export default function ModelViewer({ url, title, tintHex }: {
  url: string; title?: string;
  /** Optional colourway tint multiplied over the model's materials
   * (null/undefined restores the model's own colours). */
  tintHex?: string | null;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const matsRef = useRef<Array<{ mat: THREE.MeshStandardMaterial; orig: string }>>([]);
  const tintRef = useRef<string | null>(tintHex ?? null);
  tintRef.current = tintHex ?? null;

  useEffect(() => {
    for (const entry of matsRef.current) {
      try { entry.mat.color.set(tintHex ?? entry.orig); } catch { /* material gone */ }
    }
  }, [tintHex]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let disposed = false;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2));
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';
    renderer.domElement.style.display = 'block';
    renderer.domElement.style.touchAction = 'none';
    renderer.domElement.style.cursor = 'grab';
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 200);
    scene.add(new THREE.AmbientLight(0xffffff, 1.15));
    const key = new THREE.DirectionalLight(0xffffff, 2.2);
    key.position.set(2, 3, 2);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0xbfd9ff, 0.8);
    fill.position.set(-2, 1, -2);
    scene.add(fill);
    const group = new THREE.Group();
    scene.add(group);

    let radius = 1, cx = 0, cy = 0, cz = 0, dist = 4;
    const frame = () => {
      const w = host.clientWidth || 320;
      const h = host.clientHeight || 240;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.position.set(cx, cy, cz + dist);
      camera.lookAt(cx, cy, cz);
      camera.updateProjectionMatrix();
    };

    new GLTFLoader().load(url, gltf => {
      if (disposed) return;
      group.add(gltf.scene);
      matsRef.current = [];
      gltf.scene.traverse(obj => {
        const mesh = obj as THREE.Mesh;
        const mat = mesh.material as THREE.Material | THREE.Material[] | undefined;
        for (const m of Array.isArray(mat) ? mat : mat ? [mat] : []) {
          const std = m as THREE.MeshStandardMaterial;
          if (std && std.isMeshStandardMaterial) {
            const orig = `#${std.color.getHexString()}`;
            matsRef.current.push({ mat: std, orig });
            try { std.color.set(tintRef.current ?? orig); } catch { /* keep original */ }
          }
        }
      });
      const box = new THREE.Box3().setFromObject(gltf.scene);
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      radius = Math.max(size.x, size.y, size.z) || 1;
      cx = center.x; cy = center.y; cz = center.z;
      dist = radius * 2.4;
      frame();
    }, undefined, () => { if (!disposed) setError('Could not load this 3D model.'); });

    let dragging = false, lastX = 0, lastY = 0;
    const onDown = (e: PointerEvent) => {
      dragging = true; lastX = e.clientX; lastY = e.clientY;
      renderer.domElement.setPointerCapture(e.pointerId);
      renderer.domElement.style.cursor = 'grabbing';
    };
    const onMove = (e: PointerEvent) => {
      if (!dragging) return;
      group.rotation.y += (e.clientX - lastX) * 0.01;
      group.rotation.x = THREE.MathUtils.clamp(
        group.rotation.x + (e.clientY - lastY) * 0.005, -0.9, 0.9);
      lastX = e.clientX; lastY = e.clientY;
    };
    const onUp = () => {
      dragging = false;
      renderer.domElement.style.cursor = 'grab';
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      dist = THREE.MathUtils.clamp(dist * (1 + e.deltaY * 0.001), radius * 0.9, radius * 9);
      frame();
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointermove', onMove);
    renderer.domElement.addEventListener('pointerup', onUp);
    renderer.domElement.addEventListener('wheel', onWheel, { passive: false });

    const ro = new ResizeObserver(frame);
    ro.observe(host);
    frame();
    let raf = 0;
    const loop = () => {
      raf = requestAnimationFrame(loop);
      renderer.render(scene, camera);
    };
    loop();

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener('pointerdown', onDown);
      renderer.domElement.removeEventListener('pointermove', onMove);
      renderer.domElement.removeEventListener('pointerup', onUp);
      renderer.domElement.removeEventListener('wheel', onWheel);
      group.traverse(obj => {
        const mesh = obj as THREE.Mesh;
        mesh.geometry?.dispose?.();
        const mat = mesh.material as THREE.Material | THREE.Material[] | undefined;
        if (Array.isArray(mat)) mat.forEach(m => m.dispose());
        else mat?.dispose?.();
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [url]);

  return <div className="model-viewer" ref={hostRef} role="img"
    aria-label={title ? `3D model: ${title}` : '3D model'}>
    {error && <p className="ws-error model-viewer-error">{error}</p>}
  </div>;
}
