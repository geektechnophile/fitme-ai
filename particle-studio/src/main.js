import './style.css';
import * as THREE from 'three';
import { GPUComputationRenderer } from 'three/addons/misc/GPUComputationRenderer.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshSurfaceSampler } from 'three/addons/math/MeshSurfaceSampler.js';

const canvas = document.querySelector('#scene');
const notice = document.querySelector('#notice');
let renderer;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); }
catch (error) { notice.hidden = false; notice.textContent = 'This experience requires a browser with WebGL support.'; throw error; }
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setClearColor(0x000000, 0);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 1, .1, 100);
camera.position.set(0, .15, 6.8);
const group = new THREE.Group(); scene.add(group);
const WIDTH = 160, COUNT = WIDTH * WIDTH;
const gpu = new GPUComputationRenderer(WIDTH, WIDTH, renderer);
const initial = gpu.createTexture();
const data = initial.image.data;
// Sample a tailored, sleeveless dress surface. The resulting points can later be
// replaced by surface samples from a Blender-exported glTF mesh.
for (let i = 0; i < COUNT; i++) {
  const t = Math.random(), angle = Math.random() * Math.PI * 2;
  let y, rx, rz, x, z;
  if (t < .88) {
    const u = Math.random(); y = 1.35 - u * 2.72;
    if (u < .14) { rx = .30 + u * 1.35; rz = .17 + u * .5; }
    else if (u < .40) { const k = (u - .14) / .26; rx = .49 - k * .19; rz = .24 - k * .06; }
    else { const k = (u - .40) / .60; rx = .30 + k * .63; rz = .18 + k * .26; }
    const folds = 1 + .075 * Math.cos(angle * 9 + u * 2) * Math.max(0, (u - .35));
    x = Math.cos(angle) * rx * folds; z = Math.sin(angle) * rz * folds;
    y += Math.sin(angle * 9) * .035 * Math.max(0, (u - .65));
  } else {
    // Curved straps bridge the neckline and shoulders.
    const side = Math.random() < .5 ? -1 : 1, u = Math.random();
    x = side * (.23 + .20 * u) + (Math.random() - .5) * .045;
    y = 1.25 + Math.sin(u * Math.PI) * .24;
    z = (Math.random() < .5 ? 1 : -1) * (.13 + .05 * u) + (Math.random() - .5) * .035;
  }
  const j = i * 4; data[j] = x; data[j+1] = y; data[j+2] = z; data[j+3] = Math.random();
}
const variable = gpu.addVariable('texturePosition', `
uniform sampler2D original; uniform float time; uniform float spread; uniform float delta;
void main(){
 vec2 uv=gl_FragCoord.xy/resolution.xy; vec4 base=texture2D(original,uv); vec4 current=texture2D(texturePosition,uv);
 float seed=base.w*6.28318; vec3 p=base.xyz;
 vec3 drift=vec3(sin(time*.42+seed+p.y*2.0),cos(time*.35+seed*2.0+p.x*3.0),sin(time*.31+seed*3.0+p.y))*0.025;
 vec3 cloud=vec3(sin(seed*4.2+p.y*2.0),cos(seed*2.7+p.x*4.0),sin(seed*3.8+p.y*3.0))*vec3(.85,.68,.55);
 cloud+=vec3(sin(time*.3+seed),cos(time*.25+seed),sin(time*.2+seed*2.))*0.18;
 vec3 target=p+drift+cloud*spread;
 current.xyz += (target-current.xyz)*min(1.0,delta*2.0);
 gl_FragColor=vec4(current.xyz,base.w);
}`, initial);
gpu.setVariableDependencies(variable, [variable]);
variable.material.uniforms.original = { value: initial };
variable.material.uniforms.time = { value: 0 };
variable.material.uniforms.spread = { value: 0 };
variable.material.uniforms.delta = { value: .016 };
const error = gpu.init();
if (error) { notice.hidden = false; notice.textContent = 'GPU particle simulation is unavailable on this device.'; console.error(error); }
// Import a self-contained Blender-exported GLB and distribute points over all
// mesh surfaces in proportion to their world-space surface area.
const garmentInput = document.querySelector('#garment-file');
garmentInput.addEventListener('change', async () => {
  const file = garmentInput.files?.[0];
  if (!file) return;
  let url;
  try {
    if (!file.name.toLowerCase().endsWith('.glb')) throw new Error('Please choose a self-contained .glb file.');
    notice.hidden = false; notice.textContent = 'Loading garment…';
    url = URL.createObjectURL(file);
    const gltf = await new GLTFLoader().loadAsync(url);
    gltf.scene.updateMatrixWorld(true);
    const meshes = [], box = new THREE.Box3();
    gltf.scene.traverse(object => {
      if (!object.isMesh || !object.geometry?.attributes.position) return;
      // Bake node transforms before sampling so multiple meshes align correctly.
      const geometry = object.geometry.clone();
      geometry.applyMatrix4(object.matrixWorld);
      const mesh = new THREE.Mesh(geometry);
      const position = geometry.getAttribute('position');
      const idx = geometry.index;
      const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
      let area = 0;
      const length = idx ? idx.count : position.count;
      for (let n = 0; n + 2 < length; n += 3) {
        a.fromBufferAttribute(position, idx ? idx.getX(n) : n);
        b.fromBufferAttribute(position, idx ? idx.getX(n+1) : n+1);
        c.fromBufferAttribute(position, idx ? idx.getX(n+2) : n+2);
        area += new THREE.Triangle(a,b,c).getArea();
      }
      geometry.computeBoundingBox(); box.union(geometry.boundingBox);
      if (area > 0) meshes.push({ mesh, area, sampler: new MeshSurfaceSampler(mesh).build() });
      else geometry.dispose();
    });
    if (!meshes.length || box.isEmpty()) throw new Error('No usable mesh surface found in this file.');
    const size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
    const scale = 2.72 / Math.max(size.x, size.y, size.z);
    const totalArea = meshes.reduce((sum, item) => sum + item.area, 0);
    const point = new THREE.Vector3();
    for (let i = 0; i < COUNT; i++) {
      let choice = Math.random() * totalArea, selected = meshes[meshes.length - 1];
      for (const item of meshes) { choice -= item.area; if (choice <= 0) { selected = item; break; } }
      selected.sampler.sample(point); point.sub(center).multiplyScalar(scale);
      const j = i * 4; data[j] = point.x; data[j+1] = point.y; data[j+2] = point.z; data[j+3] = Math.random();
    }
    initial.needsUpdate = true;
    if (!error) {
      gpu.renderTexture(initial, variable.renderTargets[0]);
      gpu.renderTexture(initial, variable.renderTargets[1]);
    }
    meshes.forEach(item => item.mesh.geometry.dispose());
    notice.textContent = 'Garment loaded';
    setTimeout(() => { notice.hidden = true; }, 2200);
  } catch (err) { notice.hidden = false; notice.textContent = `Could not load garment: ${err.message}`; }
  finally { if (url) URL.revokeObjectURL(url); garmentInput.value = ''; }
});
const positions = new Float32Array(COUNT * 3), refs = new Float32Array(COUNT * 2);
for (let i = 0; i < COUNT; i++) { refs[i*2] = (i % WIDTH + .5) / WIDTH; refs[i*2+1] = (Math.floor(i / WIDTH) + .5) / WIDTH; }
const geometry = new THREE.BufferGeometry();
geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
geometry.setAttribute('reference', new THREE.BufferAttribute(refs, 2));
const material = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { positions: { value: initial }, pixelRatio: { value: Math.min(devicePixelRatio, 2) } }, vertexShader: `
 attribute vec2 reference; uniform sampler2D positions; uniform float pixelRatio; varying float shade; varying float alpha;
 void main(){ vec4 p=texture2D(positions,reference); vec4 mv=modelViewMatrix*vec4(p.xyz,1.); gl_Position=projectionMatrix*mv;
 gl_PointSize=(2.0 + p.w*1.9)*pixelRatio*(6.5/-mv.z); shade=clamp(.58 + p.z*.55 + p.x*.22 + p.y*.09,0.,1.); alpha=.5+p.w*.5; }
`, fragmentShader: `
 varying float shade; varying float alpha; void main(){ vec2 p=gl_PointCoord-.5; if(length(p)>.5) discard; float edge=smoothstep(.5,.18,length(p)); vec3 dark=vec3(.27,.31,.37); vec3 light=vec3(.94,.98,1.); gl_FragColor=vec4(mix(dark,light,shade),alpha*edge); }
` });
const points = new THREE.Points(geometry, material); points.frustumCulled = false; group.add(points);
let index = 0, playing = true, elapsed = 0, last = performance.now();
const names = ['The silhouette', 'Dissolving form', 'The reassembly'];
function select(i) { index = (i + 3) % 3; document.querySelectorAll('.selector button').forEach((b,n)=>b.classList.toggle('active',n===index)); document.querySelector('#scene-name').textContent=names[index]; document.querySelector('#scene-index').textContent=`0${index+1} / 03`; }
document.querySelectorAll('.selector button').forEach(button=>button.addEventListener('click',()=>select(Number(button.dataset.index))));
document.querySelector('#prev').addEventListener('click',()=>select(index-1));
document.querySelector('#next').addEventListener('click',()=>select(index+1));
document.querySelector('#motion').addEventListener('click',event=>{ playing=!playing; event.currentTarget.innerHTML=`<span class="sound-icon">◌</span> MOTION: ${playing?'ON':'OFF'}`; });
const modal = document.querySelector('#modal');
document.querySelector('#about').addEventListener('click',()=>{modal.hidden=false; document.querySelector('#close').focus();});
document.querySelector('#close').addEventListener('click',()=>{modal.hidden=true; document.querySelector('#about').focus();});
modal.addEventListener('click',e=>{if(e.target===modal) modal.hidden=true;});
window.addEventListener('keydown',e=>{if(e.key==='Escape') modal.hidden=true; if(!modal.hidden)return; if(e.key==='ArrowLeft')select(index-1); if(e.key==='ArrowRight')select(index+1);});
function resize(){ const w=innerWidth,h=innerHeight; renderer.setSize(w,h,false); camera.aspect=w/h; camera.position.z=w<700?8.6:6.8; camera.position.y=w<700?-.25:.15; camera.updateProjectionMatrix(); }
window.addEventListener('resize',resize); resize();
function animate(now){requestAnimationFrame(animate); const dt=Math.min((now-last)/1000,.05); last=now; if(playing) elapsed+=dt; const spread = index===1 ? 1 : index===2 ? .16 + .16*(1+Math.sin(elapsed*.6)) : .04; variable.material.uniforms.time.value=elapsed; variable.material.uniforms.delta.value=playing?dt:0; variable.material.uniforms.spread.value=spread; if(!error){gpu.compute(); material.uniforms.positions.value=gpu.getCurrentRenderTarget(variable).texture;} group.rotation.y=Math.sin(elapsed*.25)*.38 + elapsed*.09; group.position.y=Math.sin(elapsed*.7)*.035; renderer.render(scene,camera); }
requestAnimationFrame(animate);
